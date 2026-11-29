import { useEffect, useState } from 'react';
import { Modal, StyleSheet, Text, TextInput, View } from 'react-native';
import { isMotiqDesktop } from '../lib/desktopConfig';
import { Colors, fonts, radius, type, useStyles, useTheme } from '../theme';
import { Button, Segmented } from './ui';

type Step = 0 | 1 | 2;

/** First-run wizard for the Electron desktop shell — at most 3 screens. */
export default function FirstRunDesktop() {
  const { c } = useTheme();
  const s = useStyles(makeStyles);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>(0);
  const [key, setKey] = useState('');
  const [backend, setBackend] = useState<'robodk_sim' | 'mock'>('robodk_sim');
  const [visionMode, setVisionMode] = useState('synthetic');
  const [hint, setHint] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isMotiqDesktop() || typeof window === 'undefined' || !window.motiqDesktop) return;
    window.motiqDesktop.getConfig().then((cfg) => {
      if (!cfg.firstRunComplete) {
        setOpen(true);
        setHint(cfg.robodkHint || '');
        if (cfg.backend === 'mock') setBackend('mock');
        if (cfg.visionMode) setVisionMode(String(cfg.visionMode));
      }
    });
  }, []);

  if (!open) return null;

  const save = async () => {
    setBusy(true);
    const cfg = await window.motiqDesktop?.saveFirstRun({ xaiApiKey: key.trim(), backend, visionMode });
    if (cfg && typeof window !== 'undefined') {
      window.__MOTIQ_DESKTOP__ = { ...window.__MOTIQ_DESKTOP__, ...cfg, MOTIQ_DESKTOP: '1' };
      window.dispatchEvent(new Event('motiq-desktop-config'));
    }
    setBusy(false);
    setOpen(false);
  };

  const titles = ['Welcome to MOTIQ', 'Voice API key', 'Camera'] as const;
  const bodies = [
    'Full control on this PC: local bridge, vision inference, teach, and simulation. Choose how Motiq drives the arm.',
    'Paste an xAI API key to enable voice. You can skip and add it later in Settings.',
    'Synthetic needs no camera. Webcam / RealSense are optional for live preview.',
  ] as const;

  return (
    <Modal visible animationType="fade" transparent>
      <View style={s.scrim}>
        <View style={s.card}>
          <Text style={s.stepLabel}>
            {step + 1} / 3
          </Text>
          <Text style={s.title}>{titles[step]}</Text>
          <Text style={s.body}>{bodies[step]}</Text>

          {step === 0 && (
            <>
              {!!hint && <Text style={s.hint}>{hint}</Text>}
              <Text style={s.label}>Simulation backend</Text>
              <Segmented
                value={backend}
                onChange={(v) => setBackend(v as 'robodk_sim' | 'mock')}
                options={[
                  { id: 'robodk_sim', label: 'RoboDK' },
                  { id: 'mock', label: 'Mock' },
                ]}
              />
              <Text style={s.hint}>Install RoboDK separately for the default sim. Mock works without it.</Text>
            </>
          )}

          {step === 1 && (
            <>
              <Text style={s.label}>xAI API key</Text>
              <TextInput
                style={s.input}
                value={key}
                onChangeText={setKey}
                placeholder="xai-... (optional)"
                placeholderTextColor={c.faint}
                autoCapitalize="none"
                autoCorrect={false}
                secureTextEntry
              />
            </>
          )}

          {step === 2 && (
            <>
              <Text style={s.label}>Camera</Text>
              <Segmented
                value={visionMode}
                onChange={setVisionMode}
                options={[
                  { id: 'synthetic', label: 'Synthetic' },
                  { id: 'webcam', label: 'Webcam' },
                  { id: 'realsense', label: 'RealSense' },
                ]}
              />
              <Text style={s.hint}>Unsigned build — OS may warn on first launch. Training notebooks are not installed.</Text>
            </>
          )}

          <View style={s.actions}>
            {step > 0 && (
              <Button label="Back" variant="ghost" disabled={busy} onPress={() => setStep((step - 1) as Step)} />
            )}
            {step < 2 ? (
              <Button label="Next" icon="arrow-forward" variant="primary" onPress={() => setStep((step + 1) as Step)} />
            ) : (
              <Button label="Start Motiq" icon="checkmark" variant="primary" loading={busy} onPress={save} />
            )}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const makeStyles = (c: Colors) =>
  StyleSheet.create({
    scrim: {
      flex: 1,
      backgroundColor: 'rgba(0,0,0,0.55)',
      alignItems: 'center',
      justifyContent: 'center',
      padding: 24,
    },
    card: {
      width: '100%',
      maxWidth: 480,
      backgroundColor: c.bg,
      borderRadius: radius.lg,
      padding: 20,
      gap: 10,
      borderWidth: 1,
      borderColor: c.line,
    },
    stepLabel: { ...type.overline, color: c.faint },
    title: { ...type.title, color: c.text, fontFamily: fonts.semibold },
    body: { ...type.body, color: c.dim, lineHeight: 20 },
    hint: { ...type.caption, color: c.faint, lineHeight: 16 },
    label: { ...type.caption, color: c.dim, marginTop: 4, fontFamily: fonts.semibold },
    input: {
      borderWidth: 1,
      borderColor: c.line,
      borderRadius: radius.md,
      paddingHorizontal: 12,
      paddingVertical: 10,
      color: c.text,
      fontFamily: fonts.mono,
    },
    actions: { marginTop: 8, flexDirection: 'row', gap: 8, justifyContent: 'flex-end' },
  });
