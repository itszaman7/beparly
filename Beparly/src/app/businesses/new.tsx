import { randomUUID } from 'expo-crypto';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText as Text } from '@/components/app-text';
import { useAuth } from '@/features/auth/auth-context';
import { api } from '@/services/api';

export default function NewBusinessScreen() {
  const { session, refreshBusinesses } = useAuth();
  const [openingCash, setOpeningCash] = useState('');
  const [commandId] = useState(randomUUID);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [phone, setPhone] = useState('');
  const [busy, setBusy] = useState(false);
  const [createdBusinessId, setCreatedBusinessId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const canCreate = session?.businesses.some((business) => business.role === 'owner');

  async function create() {
    if (!session || !canCreate || busy) return;
    if (!name.trim() || !address.trim()) {
      setError('Enter a shop name and address.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      let businessId = createdBusinessId;
      if (!businessId) {
        const { business } = await api.createBusiness(session.token, {
          name: name.trim(), address: address.trim(), phone: phone.trim(), opening_cash: openingCash.trim() || '0',
        }, commandId);
        businessId = business.id;
        setCreatedBusinessId(businessId);
      }
      await refreshBusinesses(businessId);
      router.replace('/');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not create the shop.');
    } finally {
      setBusy(false);
    }
  }

  return <SafeAreaView style={styles.safe}>
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
      <Pressable onPress={() => router.back()} accessibilityRole="button"><Text style={styles.back}>‹ Back</Text></Pressable>
      <Text style={styles.title}>Create a new shop</Text>
      <Text style={styles.hint}>The new shop will have its own stock, contacts, sales and money records.</Text>
      {!canCreate ? <Text style={styles.error}>Only an existing business owner can create another shop.</Text> : <View style={styles.form}>
        <Text style={styles.label}>Shop name</Text>
        <TextInput value={name} onChangeText={setName} maxLength={160} style={styles.input}
          placeholder="e.g. City Store" accessibilityLabel="Shop name" editable={!busy && !createdBusinessId} />
        <Text style={styles.label}>Shop address</Text>
        <TextInput value={address} onChangeText={setAddress} maxLength={255} style={[styles.input, styles.address]}
          placeholder="Street, market or area" accessibilityLabel="Shop address" multiline editable={!busy && !createdBusinessId} />
        <Text style={styles.label}>Opening cash (৳, optional)</Text>
        <TextInput style={styles.input} value={openingCash} onChangeText={setOpeningCash} inputMode="decimal"
          placeholder="0.00" accessibilityLabel="Opening cash" editable={!busy && !createdBusinessId} />
        <Text style={styles.hint}>Enter the cash already in this shop when it starts using GotiBooks.</Text>
        <Text style={styles.label}>Shop phone (optional)</Text>
        <TextInput value={phone} onChangeText={setPhone} maxLength={20} style={styles.input}
          placeholder="Phone number" accessibilityLabel="Shop phone" keyboardType="phone-pad" editable={!busy && !createdBusinessId} />
        {!!error && <Text style={styles.error}>{error}</Text>}
        <Pressable onPress={() => void create()} disabled={busy} accessibilityRole="button" style={[styles.save, busy && styles.disabled]}>
          <Text style={styles.saveText}>{busy ? 'Working…' : createdBusinessId ? 'Continue to shop' : 'Create shop'}</Text>
        </Pressable>
      </View>}
    </ScrollView>
  </SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#F6F8F7' },
  content: { width: '100%', maxWidth: 560, alignSelf: 'center', padding: 20, paddingBottom: 40, gap: 12 },
  back: { color: '#006D64', fontWeight: '700' },
  title: { color: '#15211F', fontSize: 25, fontWeight: '800' },
  hint: { color: '#52635E', fontSize: 13 },
  form: { gap: 10, marginTop: 12 },
  label: { color: '#52635E', fontSize: 13, fontWeight: '700' },
  input: { minHeight: 48, borderWidth: 1, borderColor: '#DCE6E2', borderRadius: 12,
    backgroundColor: 'white', paddingHorizontal: 12, color: '#15211F' },
  address: { minHeight: 88, textAlignVertical: 'top', paddingTop: 12 },
  error: { color: '#A62925', fontSize: 13 },
  save: { minHeight: 50, borderRadius: 14, backgroundColor: '#006D64', alignItems: 'center', justifyContent: 'center', marginTop: 8 },
  disabled: { opacity: 0.5 },
  saveText: { color: 'white', fontWeight: '800' },
});
