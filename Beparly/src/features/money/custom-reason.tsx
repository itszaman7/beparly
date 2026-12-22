import { useEffect, useState } from 'react';
import { Button, Input, Text, XStack, YStack } from 'tamagui';

import { palette } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import { api } from '@/services/api';

type Props = { kind: string; value: string; onChange: (text: string) => void };

export function CustomReason({ kind, value, onChange }: Props) {
  const { session } = useAuth();
  const token = session?.token;
  const businessId = session?.account?.business.id;
  const [labels, setLabels] = useState<string[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    if (token && businessId) {
      api.moneyReasons(token, businessId, kind)
        .then(result => { if (active) setLabels(result.reasons ?? []); })
        .catch(() => { if (active) setFailed(true); });
    }
    return () => { active = false; };
  }, [token, businessId, kind]);

  const matches = labels.filter(label => label.toLowerCase().includes(value.trim().toLowerCase()));
  return <YStack gap={7}>
    <Text fontWeight="700">Custom reason (optional)</Text>
    <Input accessibilityLabel="Custom reason" placeholder="Type a new reason or search saved ones"
      maxLength={80} value={value} onChangeText={onChange} height={48} borderColor={palette.border} />
    <Text fontSize={12} color="#52635E">{failed ? 'Saved reasons unavailable. You can still type a reason.' :
      'Saved with this payment and shared with your team for this transaction type.'}</Text>
    {!!matches.length && <XStack flexWrap="wrap" gap={6}>
      {matches.slice(0, 5).map(label => <Button key={label} minHeight={44} maxWidth="100%"
        backgroundColor={palette.primarySoft} onPress={() => onChange(label)}>
        <Text numberOfLines={1} color={palette.primaryDeep}>{label}</Text>
      </Button>)}
    </XStack>}
  </YStack>;
}
