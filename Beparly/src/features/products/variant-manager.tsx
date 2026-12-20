import * as Crypto from 'expo-crypto';
import { router, useFocusEffect, type Href } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { palette, radius, spacing } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import { api, type ProductAttribute, type Variant } from '@/services/api';
import { formatBdt, validDecimal } from './product-rules';

type Draft = {
  id: string; variantId?: string; selections: Record<string, string>;
  sku: string; barcode: string; buying: string; selling: string; wholesale: string; minimum: string;
};

function Button({ label, onPress, disabled = false, primary = false }: {
  label: string; onPress: () => void; disabled?: boolean; primary?: boolean;
}) {
  return <Pressable accessibilityRole="button" disabled={disabled} accessibilityState={{ disabled }}
    onPress={onPress} style={[styles.button, primary && styles.primary, disabled && { opacity: 0.45 }]}>
    <Text style={[styles.buttonText, primary && { color: palette.surface }]}>{label}</Text>
  </Pressable>;
}

function Field({ label, value, onChange, numeric = false, placeholder }: {
  label: string; value: string; onChange: (value: string) => void; numeric?: boolean; placeholder?: string;
}) {
  return <View style={styles.field}><Text style={styles.label}>{label}</Text>
    <TextInput accessibilityLabel={label} value={value} onChangeText={onChange} style={styles.input}
      keyboardType={numeric ? 'decimal-pad' : 'default'} placeholder={placeholder} placeholderTextColor={palette.muted} />
  </View>;
}

export function VariantManager({ productId, onChanged }: { productId: string; onChanged?: () => Promise<void> }) {
  const { session } = useAuth();
  const token = session?.token;
  const businessId = session?.account?.business.id;
  const permissions = session?.account?.permissions ?? [];
  const unrestricted = session?.account?.role === 'owner' || session?.account?.uses_legacy_access !== false;
  const canManage = unrestricted || permissions.includes('catalog.variants');
  const canPrices = unrestricted || permissions.includes('catalog.prices');
  const canCosts = unrestricted || permissions.includes('catalog.cost');
  const canArchive = canManage && (unrestricted || permissions.includes('catalog.archive'));
  const [variants, setVariants] = useState<Variant[]>([]);
  const [attributes, setAttributes] = useState<ProductAttribute[]>([]);
  const [loading, setLoading] = useState(true);
  const [showRemoved, setShowRemoved] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [removing, setRemoving] = useState<Variant | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [formError, setFormError] = useState('');

  const load = useCallback(async () => {
    if (!token || !businessId) return;
    setLoading(true);
    try {
      const [list, definitions] = await Promise.all([
        api.productVariants(token, businessId, productId),
        api.productAttributes(token, businessId, productId),
      ]);
      setVariants(list.variants);
      setAttributes(definitions.attributes);
      setError('');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load variants.'); }
    finally { setLoading(false); }
  }, [token, businessId, productId]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));

  function open(variant?: Variant) {
    setFormError('');
    setDraft({
      id: Crypto.randomUUID(), variantId: variant?.id,
      selections: variant ? { ...variant.selections } : Object.fromEntries(attributes.map(attribute => [attribute.name, ''])),
      sku: variant?.sku ?? '', barcode: variant?.barcode ?? '', buying: variant?.purchase_price ?? '',
      selling: variant?.retail_price ?? '', wholesale: variant?.wholesale_price ?? '', minimum: variant?.minimum_stock ?? '0',
    });
  }

  async function save() {
    if (!draft || !token || !businessId || busy) return;
    if (attributes.some(attribute => !draft.selections[attribute.name]?.trim())) {
      setFormError('Enter a value for every attribute.'); return;
    }
    if (![draft.buying, draft.selling, draft.wholesale].every(value => validDecimal(value, 2, true))
        || !validDecimal(draft.minimum, 3)) {
      setFormError('Enter valid nonnegative prices and low-stock quantity.'); return;
    }
    setBusy(true); setFormError('');
    try {
      const fields = {
        sku: draft.sku.trim(), barcode: draft.barcode.trim(), minimum_stock: draft.minimum.trim(),
        ...(canPrices ? { retail_price: draft.selling.trim() || null, wholesale_price: draft.wholesale.trim() || null } : {}),
        ...(canPrices && canCosts ? { purchase_price: draft.buying.trim() || null } : {}),
      };
      const selections = Object.fromEntries(Object.entries(draft.selections).map(([name, value]) => [name, value.trim()]));
      if (draft.variantId) {
        const original = variants.find(variant => variant.id === draft.variantId)!;
        const changed = attributes.some(attribute => selections[attribute.name] !== original.selections[attribute.name]);
        await api.updateVariant(token, businessId, productId, draft.variantId, { ...fields, ...(changed ? { selections } : {}) });
      } else {
        await api.createVariant(token, businessId, productId, {
          ...fields, id: draft.id, selections, base_unit: variants[0]?.base_unit ?? 'Piece',
        }, draft.id);
      }
      setDraft(null);
      await Promise.all([load(), onChanged?.()]);
    } catch (cause) { setFormError(cause instanceof Error ? cause.message : 'Could not save this variant.'); }
    finally { setBusy(false); }
  }

  async function setActive(variant: Variant, isActive: boolean) {
    if (!token || !businessId || busy) return;
    setBusy(true); setError('');
    try {
      await api.updateVariant(token, businessId, productId, variant.id, { is_active: isActive });
      setRemoving(null);
      await Promise.all([load(), onChanged?.()]);
    } catch (cause) {
      setRemoving(null);
      setError(cause instanceof Error ? cause.message : 'Could not update this variant.');
    } finally { setBusy(false); }
  }

  return <View style={styles.list}>
    {canManage && <Button primary label="Add variant" disabled={busy || loading || !attributes.length} onPress={() => open()} />}
    <View style={styles.tabs}>
      <Button label="Active" primary={!showRemoved} onPress={() => setShowRemoved(false)} />
      <Button label="Removed" primary={showRemoved} onPress={() => setShowRemoved(true)} />
    </View>
    {!!error && <View style={styles.field}><Text accessibilityRole="alert" style={styles.error}>{error}</Text>
      <Button label="Retry" disabled={busy || loading} onPress={() => void load()} /></View>}
    {loading && !variants.length ? <ActivityIndicator color={palette.primary} /> : null}
    {!loading && !variants.some(variant => variant.is_active !== showRemoved) && <Text style={styles.muted}>
      {showRemoved ? 'No removed variants.' : 'No active variants. Add a variant to start selling.'}
    </Text>}
    {variants.filter(variant => variant.is_active !== showRemoved).map(variant => <View key={variant.id} style={styles.card}>
      <Pressable accessibilityRole="button" onPress={() => router.push(`/products/${productId}/variants/${variant.id}` as Href)}>
        <Text style={styles.title}>{variant.label}</Text>
        <Text style={styles.muted}>{variant.sku} · {variant.retail_price === null ? 'Price at checkout' : formatBdt(variant.retail_price)}</Text>
        <Text style={styles.muted}>Stock {variant.sellable_stock ?? '0'} {variant.base_unit}</Text>
      </Pressable>
      <View style={styles.tabs}>
        {canManage && <Button label="Edit" disabled={busy} onPress={() => open(variant)} />}
        {canArchive && <Button label={variant.is_active ? 'Remove' : 'Restore'} disabled={busy}
          onPress={() => variant.is_active ? setRemoving(variant) : void setActive(variant, true)} />}
        <Button label="Details" onPress={() => router.push(`/products/${productId}/variants/${variant.id}` as Href)} />
      </View>
    </View>)}
    <Modal transparent visible={!!draft} animationType="slide" onRequestClose={() => { if (!busy) setDraft(null); }}>
      <KeyboardAvoidingView style={styles.backdrop} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <View style={styles.modal}>
          <Text style={styles.heading}>{draft?.variantId ? 'Edit variant' : 'Add variant'}</Text>
          <ScrollView style={{ minHeight: 0, flexShrink: 1 }} contentContainerStyle={styles.form} keyboardShouldPersistTaps="handled">
            {attributes.map(attribute => <Field key={attribute.id} label={attribute.name + ' *'}
              value={draft?.selections[attribute.name] ?? ''}
              placeholder={attribute.values.slice(0, 3).map(value => value.value).join(', ')}
              onChange={value => setDraft(current => current && { ...current, selections: { ...current.selections, [attribute.name]: value } })} />)}
            {draft?.variantId && <Text style={styles.muted}>Attribute values can be corrected before stock or documents are recorded.</Text>}
            {canPrices && canCosts && <Field label="Buying price (৳)" numeric value={draft?.buying ?? ''} onChange={buying => setDraft(current => current && { ...current, buying })} />}
            {canPrices && <><Field label="Selling price (৳)" numeric placeholder="Enter at checkout if blank" value={draft?.selling ?? ''} onChange={selling => setDraft(current => current && { ...current, selling })} />
              <Field label="Wholesale price (৳)" numeric value={draft?.wholesale ?? ''} onChange={wholesale => setDraft(current => current && { ...current, wholesale })} /></>}
            <Field label="SKU (auto if blank)" value={draft?.sku ?? ''} onChange={sku => setDraft(current => current && { ...current, sku })} />
            <Field label="Barcode (auto if blank)" value={draft?.barcode ?? ''} onChange={barcode => setDraft(current => current && { ...current, barcode })} />
            <Field label="Low-stock threshold" numeric value={draft?.minimum ?? '0'} onChange={minimum => setDraft(current => current && { ...current, minimum })} />
            {!!formError && <Text accessibilityRole="alert" style={styles.error}>{formError}</Text>}
          </ScrollView>
          <View style={styles.tabs}><Button label="Cancel" disabled={busy} onPress={() => setDraft(null)} />
            <Button primary label={busy ? 'Saving…' : 'Save variant'} disabled={busy} onPress={() => void save()} /></View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
    <Modal transparent visible={!!removing} animationType="fade" onRequestClose={() => { if (!busy) setRemoving(null); }}>
      <View style={styles.backdrop}><View style={styles.modal}>
        <Text style={styles.heading}>Remove {removing?.label}?</Text>
        <Text style={styles.muted}>This hides the variant from new sales. You can restore it from Removed. Clear any remaining stock first.</Text>
        <View style={styles.tabs}><Button label="Cancel" disabled={busy} onPress={() => setRemoving(null)} />
          <Button primary label={busy ? 'Removing…' : 'Remove variant'} disabled={busy} onPress={() => { if (removing) void setActive(removing, false); }} /></View>
      </View></View>
    </Modal>
  </View>;
}

const styles = StyleSheet.create({
  list: { gap: spacing.md }, tabs: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  card: { paddingVertical: spacing.md, borderBottomWidth: 1, borderBottomColor: palette.border, gap: spacing.sm },
  title: { fontSize: 15, fontWeight: '700', color: palette.ink },
  heading: { fontSize: 19, fontWeight: '700', color: palette.ink },
  muted: { fontSize: 13, color: palette.secondary, lineHeight: 19 },
  button: { minHeight: 44, paddingHorizontal: spacing.md, paddingVertical: spacing.sm,
    borderWidth: 1, borderColor: palette.border, borderRadius: radius.sm, justifyContent: 'center', alignItems: 'center' },
  primary: { backgroundColor: palette.primary, borderColor: palette.primary },
  buttonText: { color: palette.primaryDeep, fontWeight: '700', fontSize: 14 },
  backdrop: { flex: 1, backgroundColor: '#00000066', justifyContent: 'center', alignItems: 'center', padding: spacing.lg },
  modal: { width: '100%', maxWidth: 520, maxHeight: '90%', backgroundColor: palette.surface,
    borderRadius: radius.md, padding: spacing.lg, gap: spacing.md },
  form: { gap: spacing.md, paddingBottom: spacing.md }, field: { gap: spacing.xs },
  label: { color: palette.ink, fontSize: 14, fontWeight: '600' },
  input: { minHeight: 48, borderWidth: 1, borderColor: palette.border, borderRadius: radius.sm,
    paddingHorizontal: spacing.md, fontSize: 15, color: palette.ink },
  error: { color: palette.rose, fontSize: 13, lineHeight: 19 },
});
