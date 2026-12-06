import { router } from 'expo-router';
import { useState } from 'react';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Button, Input, Text, YStack } from 'tamagui';

import { useAuth } from '@/features/auth/auth-context';
import { api } from '@/services/api';

export default function RegisterScreen() {
  const { session, refreshBusinesses, signOut } = useAuth();
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function confirm() {
    setBusy(true);
    setError('');
    try {
      const result = await api.confirmTeamVerification(code.trim(), password, session?.token);
      if (result.purpose === 'phone') await signOut();
      else if (session) await refreshBusinesses(result.business_id);
      router.replace(session && result.purpose === 'invite' ? '/' : '/sign-in');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not verify the code.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1 }}>
      <YStack padding={24} gap={12}>
        <Text fontSize={24} fontWeight="700">Verify team access</Text>
        <Text>Enter the code from your team manager or text message. If you already have an account, sign in first.</Text>
        <Input accessibilityLabel="Verification code" placeholder="Verification code" value={code}
          onChangeText={setCode} autoCapitalize="none" autoCorrect={false} maxLength={40} />
        <Input accessibilityLabel={session ? 'Current password for a phone change' : 'Choose a password'}
          placeholder={session ? 'Current password for a phone change' : 'Choose a password'}
          value={password} onChangeText={setPassword} secureTextEntry maxLength={128} />
        {error ? <Text color="#A62925" accessibilityRole="alert">{error}</Text> : null}
        <Button disabled={busy || code.trim().length !== 32} onPress={() => void confirm()}>
          {busy ? 'Verifying…' : 'Verify code'}
        </Button>
        <Button onPress={() => router.replace(session ? '/explore' : '/sign-in')}>Back</Button>
      </YStack>
    </SafeAreaView>
  );
}
