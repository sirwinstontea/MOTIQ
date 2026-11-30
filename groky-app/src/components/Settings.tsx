import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from 'react-native';
import env from '../lib/config';
import { armLabel, rememberActiveArm } from '../lib/activeArm';
import { armSelectNotice, restartDesktopServices } from '../lib/desktopConfig';
import { armCanBeSelected, armStatusLabel } from '../lib/robotCatalog';
import {
  fetchChooserState,
  getChooserUrl,
  patchChooserHardware,
  selectChooserRobot,
  setChooserUrl,
  type ChooserRobot,
  type ChooserState,
} from '../lib/chooser';
import { chooserMissingHint, desktopHasVoiceKey, hardwareHint, isMotiqDesktop, voiceKeyStatus } from '../lib/desktopConfig';
import { setFullAccess, useFullAccess } from '../lib/fullAccess';
import { devices } from '../devices';
import { Colors, Mode, radius, shadowFloat, type, useStyles, useTheme } from '../theme';
import ObjectsWizard from './ObjectsWizard';
import { Button, IconButton, Segmented } from './ui';

const modes: { id: Mode; label: string }[] = [
  { id: 'system', label: 'System' },
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' },
];

const backends: { id: string; label: string }[] = [
  { id: 'mock', label: 'Mock' },
  { id: 'robodk_sim', label: 'RoboDK' },
];

type Props = { open: boolean; onClose: () => void };

// modal on a 60% scrim (desktop), full-height sheet (mobile)
export default function Settings({ open, onClose }: Props) {
  const { c, mode, setMode } = useTheme();
  const s = useStyles(makeStyles);
  const mobile = useWindowDimensions().width < 641;
  const desktop = isMotiqDesktop();
  const auth = desktop
    ? voiceKeyStatus(desktopHasVoiceKey())
    : env.tokenUrl
      ? 'token server'
      : env.xaiProxy
        ? 'MOTIQ (key kept on this PC)'
        : env.xaiKey
          ? 'api key (dev)'
          : 'not set';
  const full = useFullAccess();

  const [chooserUrl, setChooserUrlState] = useState('');
  const [state, setState] = useState<ChooserState | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [apiKeyDraft, setApiKeyDraft] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const url = await getChooserUrl();
      setChooserUrlState(url);
      if (!url) {
        setState(null);
        return;
      }
      const st = await fetchChooserState();
      setState(st);
      const active = st.catalog?.find((r) => r.id === st.hardware?.active_robot);
      rememberActiveArm(armLabel(active));
    } catch (e: any) {
      setState(null);
      setErr(String(e?.message ?? e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (open && !env.launcherUrl) load();
  }, [open, load]);

  const saveUrl = async () => {
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      await setChooserUrl(chooserUrl);
      setMsg(chooserUrl.trim() ? 'Chooser URL saved on this device.' : 'Chooser URL cleared.');
      await load();
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const pickRobot = async (id: string) => {
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const row = state?.catalog?.find((r) => r.id === id);
      if (row && !armCanBeSelected(row.status)) {
        setMsg(isMotiqDesktop() ? armStatusLabel(true, row.status) : `${row.model} is not ready yet.`);
        return;
      }
      const st = await selectChooserRobot(id);
      setState(st);
      const ready = st.report?.status === 'READY';
      if (ready) {
        const chosen = st.catalog?.find((r) => r.id === (st.hardware?.active_robot || id));
        rememberActiveArm(armLabel(chosen));
      }
      const restarted = ready ? await restartDesktopServices() : null;
      const label = st.report?.label || st.report?.status || 'updated';
      setMsg(
        ready
          ? armSelectNotice(label, restarted?.outcome ?? 'unavailable', restarted?.status)
          : `${id} is not ready yet.`,
      );
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const saveVoiceKey = async (value: string) => {
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const desk = typeof window !== 'undefined' ? window.motiqDesktop : undefined;
      if (!desk?.setApiKey) {
        setErr('Voice key can be saved from the Motiq app.');
        return;
      }
      const r = await desk.setApiKey(value);
      if (!r?.ok) {
        setErr(r?.error || 'Could not save the voice key.');
        return;
      }
      if (r.cfg && typeof window !== 'undefined') {
        window.__MOTIQ_DESKTOP__ = { ...window.__MOTIQ_DESKTOP__, ...r.cfg, MOTIQ_DESKTOP: '1' };
        window.dispatchEvent(new Event('motiq-desktop-config'));
      }
      setApiKeyDraft('');
      setMsg(r.hasKey ? 'Voice key saved.' : 'Voice key removed.');
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const setBackend = async (backend: string) => {
    setBusy(true);
    setMsg(null);
    setErr(null);
    try {
      const st = await patchChooserHardware({ backend });
      setState(st);
      const ready = st.report?.status === 'READY';
      const desk = typeof window !== 'undefined' ? window.motiqDesktop : undefined;
      if (ready && desk?.setBackend && (backend === 'mock' || backend === 'robodk_sim')) {
        const saved = await desk.setBackend(backend);
        const up = saved?.status === 'Ready' || (saved?.ok === true && !saved?.status);
        setMsg(up ? (backend === 'mock' ? 'Mock simulation.' : 'RoboDK simulation.') : `Saved. ${saved?.status || 'The arm is still starting.'}`);
      } else if (ready) {
        const restarted = await restartDesktopServices();
        setMsg(
          restarted.outcome === 'ready'
            ? backend === 'mock'
              ? 'Mock simulation.'
              : 'RoboDK simulation.'
            : armSelectNotice('This setup', restarted.outcome, restarted.status),
        );
      } else {
        setMsg('That setup is not ready yet.');
      }
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setBusy(false);
    }
  };

  const robots: ChooserRobot[] = state?.catalog ?? [];
  const active = state?.hardware?.active_robot;
  const backend = state?.hardware?.backend || 'mock';
  const reportLabel = state?.report?.label || state?.report?.status;
  const blockers = state?.report?.blockers ?? [];

  return (
    <Modal visible={open} transparent animationType={mobile ? 'slide' : 'fade'} onRequestClose={onClose}>
      <Pressable style={[s.backdrop, mobile && s.backdropMobile]} onPress={onClose}>
        <Pressable style={[s.card, mobile && s.cardMobile]} onPress={() => {}}>
          <View style={s.head}>
            <Text style={s.title}>Settings</Text>
            <IconButton icon="close" size={32} onPress={onClose} label="Close" />
          </View>

          <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ paddingBottom: 8 }} keyboardShouldPersistTaps="handled">
            <Text style={[s.overline, { marginTop: 0 }]}>Appearance</Text>
            <Segmented options={modes} value={mode} onChange={setMode} stretch />

            {desktop && (
              <>
                <Text style={s.overline}>Voice</Text>
                <Text style={s.sectionHint}>{voiceKeyStatus(desktopHasVoiceKey())}. Tasks beyond pick and place use it.</Text>
                <TextInput
                  value={apiKeyDraft}
                  onChangeText={setApiKeyDraft}
                  placeholder="xai-..."
                  placeholderTextColor={c.faint}
                  autoCapitalize="none"
                  autoCorrect={false}
                  secureTextEntry
                  style={s.input}
                />
                <View style={s.rowActions}>
                  <Button
                    label="Save key"
                    size="sm"
                    onPress={() => saveVoiceKey(apiKeyDraft)}
                    disabled={busy || !apiKeyDraft.trim()}
                  />
                  {desktopHasVoiceKey() && (
                    <Button label="Remove key" size="sm" variant="ghost" onPress={() => saveVoiceKey('')} disabled={busy} />
                  )}
                </View>
              </>
            )}

            {!!env.launcherUrl && (
              <>
                <Text style={s.overline}>Setup</Text>
                {Platform.OS === 'web' ? (
                  <Button
                    label="Robot, camera and AI"
                    icon="settings-outline"
                    block
                    onPress={() => Linking.openURL(`${env.launcherUrl}/#settings`)}
                  />
                ) : (
                  <Text style={s.sectionHint}>Change these in MOTIQ on the robot PC.</Text>
                )}
              </>
            )}

            <Text style={s.overline}>Real arm</Text>
            <View style={[s.row, { borderBottomWidth: 0 }]}>
              <View style={{ flexShrink: 1 }}>
                <Text style={s.rowLabel}>Full access</Text>
                <Text style={[s.rowValue, full && { color: c.warn }]}>
                  {full ? 'Motion asks before every move' : 'Skills need approval first'}
                </Text>
              </View>
              <Switch value={full} onValueChange={setFullAccess} />
            </View>

            {/* developer details: only when the app runs without the MOTIQ launcher, which sets all of this up */}
            {!env.launcherUrl && (
            <>
            {!desktop && (
              <>
                <Text style={s.overline}>Connections</Text>
                <Row label="Grok voice" value={`${env.voiceModel} · ${env.voice}`} />
                <Row label="Auth" value={auth} color={auth === 'not set' ? c.warn : undefined} />
                {Object.values(devices).map((d, i, all) => (
                  <Row key={d.label} label={d.label} value={d.url || 'simulated'} last={i === all.length - 1} />
                ))}
                <Text style={s.hint}>Edit .env and restart the dev app to change bridge / vision URLs.</Text>
              </>
            )}
            {desktop && <Text style={s.hint}>Services run on this computer.</Text>}

            <Text style={s.overline}>Objects</Text>
            <Text style={s.sectionHint}>
              Name objects for open-vocabulary detection now. Improve accuracy downloads the optional local training pack only
              when you ask.
            </Text>
            <ObjectsWizard />

            <Text style={s.overline}>Hardware</Text>
            <Text style={s.sectionHint}>{hardwareHint(desktop)}</Text>
            {!desktop && (
              <>
                <Text style={s.fieldLabel}>Chooser URL</Text>
                <TextInput
                  value={chooserUrl}
                  onChangeText={setChooserUrlState}
                  placeholder="http://127.0.0.1:8771"
                  placeholderTextColor={c.faint}
                  autoCapitalize="none"
                  autoCorrect={false}
                  style={s.input}
                />
              </>
            )}
            <View style={s.rowActions}>
              {!desktop && <Button label="Save URL" size="sm" onPress={saveUrl} disabled={busy} />}
              <Button label="Refresh" size="sm" onPress={load} disabled={busy || loading} />
              {desktop && (
                <Button
                  label="Export diagnostics"
                  size="sm"
                  variant="ghost"
                  onPress={async () => {
                    const saved = await window.motiqDesktop?.exportDiagnostics?.();
                    if (saved) setMsg('Diagnostics saved.');
                  }}
                  disabled={busy}
                />
              )}
            </View>

            {loading && (
              <View style={s.centerRow}>
                <ActivityIndicator color={c.accent} />
              </View>
            )}

            {!loading && state && (
              <>
                <Text style={[s.fieldLabel, { marginTop: 14 }]}>Arm model</Text>
                <View style={s.robotList}>
                  {robots.map((r) => {
                    const on = r.id === active || r.active;
                    return (
                      <Pressable
                        key={r.id}
                        onPress={() => pickRobot(r.id)}
                        disabled={busy}
                        style={[s.robotRow, on && { borderColor: c.accent, backgroundColor: c.panelHi }]}
                      >
                        <View style={{ flex: 1, minWidth: 0 }}>
                          <Text style={s.robotTitle}>
                            {r.brand} {r.model}
                          </Text>
                          <Text style={s.robotMeta}>
                            {r.id} · {r.dof} DOF · {r.status}
                            {r.nominal_reach_m != null ? ` · ${r.nominal_reach_m} m` : ''}
                          </Text>
                        </View>
                        {on && <Text style={[s.robotMeta, { color: c.accent }]}>active</Text>}
                      </Pressable>
                    );
                  })}
                </View>

                <Text style={[s.fieldLabel, { marginTop: 14 }]}>Simulation backend</Text>
                <Segmented
                  options={backends}
                  value={backends.some((b) => b.id === backend) ? backend : 'mock'}
                  onChange={setBackend}
                  stretch
                />

                <Text style={[s.hint, { marginTop: 12 }]}>
                  Status: {reportLabel || '—'}
                  {blockers.length ? ` · ${blockers.length} blocker(s)` : ''}
                </Text>
                {blockers.slice(0, 3).map((b, i) => (
                  <Text key={i} style={[s.hint, { color: c.warn, marginTop: 4 }]}>
                    {b.message || b.code}
                  </Text>
                ))}
              </>
            )}

            {!loading && !state && !err && <Text style={s.hint}>{chooserMissingHint(desktop)}</Text>}

            {msg && <Text style={[s.hint, { color: c.ok, marginTop: 10 }]}>{msg}</Text>}
            {err && <Text style={[s.hint, { color: c.bad, marginTop: 10 }]}>{err}</Text>}
            </>
            )}
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  );
}

function Row({ label, value, color, last }: { label: string; value: string; color?: string; last?: boolean }) {
  const s = useStyles(makeStyles);
  return (
    <View style={[s.row, last && { borderBottomWidth: 0 }]}>
      <Text style={s.rowLabel}>{label}</Text>
      <Text style={[s.rowValue, color && { color }]} numberOfLines={1}>
        {value}
      </Text>
    </View>
  );
}

const makeStyles = (c: Colors) =>
  StyleSheet.create({
    backdrop: {
      flex: 1,
      backgroundColor: c.scrim,
      alignItems: 'center',
      justifyContent: 'center',
      padding: 20,
    },
    backdropMobile: { justifyContent: 'flex-end', padding: 0 },
    card: {
      width: '100%',
      maxWidth: 420,
      maxHeight: '90%',
      backgroundColor: c.panel,
      borderRadius: radius.lg,
      padding: 24,
      boxShadow: shadowFloat,
    },
    cardMobile: {
      maxWidth: undefined,
      maxHeight: '92%',
      minHeight: '85%',
      borderBottomLeftRadius: 0,
      borderBottomRightRadius: 0,
      paddingBottom: 40,
    },
    head: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 },
    title: { ...type.h2, color: c.text },
    overline: { ...type.overline, color: c.faint, marginTop: 20, marginBottom: 8 },
    sectionHint: { ...type.caption, color: c.faint, marginBottom: 10 },
    fieldLabel: { ...type.label, fontSize: 12, color: c.dim, marginBottom: 6 },
    input: {
      ...type.body,
      fontSize: 13,
      color: c.text,
      backgroundColor: c.bg,
      borderWidth: 1,
      borderColor: c.lineStrong,
      borderRadius: radius.md,
      paddingHorizontal: 12,
      paddingVertical: 10,
      outlineStyle: 'none',
    } as any,
    rowActions: { flexDirection: 'row', gap: 8, marginTop: 10 },
    centerRow: { paddingVertical: 16, alignItems: 'center' },
    robotList: { gap: 8 },
    robotRow: {
      borderWidth: 1,
      borderColor: c.line,
      borderRadius: radius.md,
      paddingHorizontal: 12,
      paddingVertical: 10,
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
    },
    robotTitle: { ...type.label, color: c.text },
    robotMeta: { ...type.caption, color: c.faint, marginTop: 2 },
    row: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      paddingVertical: 10,
      borderBottomWidth: 1,
      borderBottomColor: c.line,
      gap: 12,
    },
    rowLabel: { ...type.label, fontSize: 12, color: c.text },
    rowValue: { ...type.caption, fontSize: 12, color: c.faint, flexShrink: 1 },
    hint: { ...type.caption, color: c.faint, marginTop: 14 },
  });
