import { useEffect, useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';
import { isMotiqDesktop, restartDesktopServices } from '../lib/desktopConfig';
import { robotCatalog, robotCatalogReady, type UserObject } from '../lib/robotCatalog';
import { rememberTaughtObjects } from '../skills/taught';
import { Colors, fonts, radius, type, useStyles, useTheme } from '../theme';
import { Button } from './ui';

const emptyRow = (): UserObject => ({ id: '', name: '', aliases: [], role: 'pickable' });

/** Register custom object names for YOLO-World + scene class_labels (no full model training). */
export default function ObjectsWizard() {
  const { c } = useTheme();
  const s = useStyles(makeStyles);
  const [rows, setRows] = useState<UserObject[]>([emptyRow()]);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [trainBusy, setTrainBusy] = useState(false);
  const [trainingReady, setTrainingReady] = useState(false);
  const desktop = isMotiqDesktop();

  useEffect(() => {
    if (!desktop || !window.motiqDesktop?.trainingPackStatus) return;
    window.motiqDesktop.trainingPackStatus().then((r) => setTrainingReady(!!r?.installed));
  }, [desktop]);

  useEffect(() => {
    if (!robotCatalogReady()) return;
    robotCatalog.listObjects().then((r) => {
      if (!r.ok) return;
      rememberTaughtObjects(r.objects);
      if (r.objects?.length) setRows(r.objects);
    });
  }, []);

  if (!robotCatalogReady()) {
    return (
      <View style={s.box}>
        <Text style={s.title}>Your objects</Text>
        <Text style={s.hint}>The arm is still starting.</Text>
      </View>
    );
  }

  const setRow = (i: number, patch: Partial<UserObject>) =>
    setRows((all) => all.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  const save = async () => {
    const cleaned = rows
      .map((r) => ({
        ...r,
        name: r.name.trim(),
        id: (r.id || r.name).trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, ''),
        aliases: (r.aliases || [])
          .flatMap((a) => String(a).split(','))
          .map((a) => a.trim())
          .filter(Boolean),
        role: r.role || 'pickable',
      }))
      .filter((r) => r.name && r.id);
    if (!cleaned.length) {
      setMsg({ text: 'Add at least one named object.', bad: true });
      return;
    }
    setBusy(true);
    const r = await robotCatalog.registerObjects(cleaned);
    setBusy(false);
    if (r.ok) {
      const saved = r.objects.length ? r.objects : cleaned;
      rememberTaughtObjects(saved);
      setRows(saved);
      const restarted = await restartDesktopServices();
      setMsg({
        text:
          restarted.outcome === 'ready'
            ? `Saved ${saved.length} objects.`
            : `Saved ${saved.length} objects. Open Motiq again to use the new names.`,
      });
    } else setMsg({ text: r.message, bad: true });
  };

  const improveAccuracy = async () => {
    if (!window.motiqDesktop?.ensureTrainingPack) {
      setMsg({ text: 'Improve accuracy needs the Motiq desktop app.', bad: true });
      return;
    }
    setTrainBusy(true);
    setMsg({ text: 'Downloading the training pack… keep Motiq open.' });
    const r = await window.motiqDesktop.ensureTrainingPack();
    setTrainBusy(false);
    if (!r?.ok) {
      setMsg({ text: r?.error || 'Training pack install failed.', bad: true });
      return;
    }
    setTrainingReady(true);
    setMsg({
      text: r.already
        ? 'Training pack ready. Film objects, then run train from the teach tools when you have labels.'
        : 'Training pack installed. Film objects next; Motiq can fine-tune locally (GPU preferred).',
    });
  };

  return (
    <View style={s.box}>
      <Text style={s.title}>Your objects</Text>
      <Text style={s.hint}>
        Name what Motiq should recognise. Training is optional and downloads a large pack only when you ask.
      </Text>
      {rows.map((r, i) => (
        <View key={i} style={s.row}>
          <TextInput
            style={s.input}
            placeholder="name (e.g. red mug)"
            placeholderTextColor={c.faint}
            value={r.name}
            onChangeText={(v) => setRow(i, { name: v })}
            autoCapitalize="none"
          />
          <TextInput
            style={s.input}
            placeholder="aliases, comma-separated"
            placeholderTextColor={c.faint}
            value={(r.aliases || []).join(', ')}
            onChangeText={(v) => setRow(i, { aliases: v.split(',').map((x) => x.trim()) })}
            autoCapitalize="none"
          />
        </View>
      ))}
      <View style={s.actions}>
        <Button label="Add object" icon="add" size="sm" variant="secondary" onPress={() => setRows((a) => [...a, emptyRow()])} />
        <Button label="Save" icon="checkmark" size="sm" variant="primary" loading={busy} onPress={save} />
        {desktop && (
          <Button
            label={trainingReady ? 'Training pack ready' : 'Improve accuracy'}
            icon="flash"
            size="sm"
            variant="secondary"
            loading={trainBusy}
            disabled={trainingReady && !trainBusy}
            onPress={improveAccuracy}
          />
        )}
      </View>
      {msg && <Text style={[s.hint, { color: msg.bad ? c.bad : c.ok }]}>{msg.text}</Text>}
    </View>
  );
}

const makeStyles = (c: Colors) =>
  StyleSheet.create({
    box: { gap: 10, marginTop: 8 },
    title: { ...type.title, color: c.text, fontFamily: fonts.semibold },
    hint: { ...type.caption, color: c.dim, lineHeight: 18 },
    row: { gap: 6 },
    input: {
      borderWidth: 1,
      borderColor: c.line,
      borderRadius: radius.md,
      paddingHorizontal: 12,
      paddingVertical: 10,
      color: c.text,
      fontFamily: fonts.regular,
    },
    actions: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  });
