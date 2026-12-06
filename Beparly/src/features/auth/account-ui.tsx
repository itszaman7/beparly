import { router, type Href } from 'expo-router';
import type { ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, TextInput, View, type TextInputProps } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppSymbol, type AppSymbolName } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { RefreshableScrollView } from '@/components/refreshable-scroll-view';
import { appFontFamily, palette, radius, spacing } from '@/constants/design-system';

export const teamGrants = ['team.view', 'team.assign', 'team.suspend', 'team.invite', 'team.change_phone'];

export function AccountPage({ title, subtitle, back, children, footer, onRefresh }: {
  title: string; subtitle?: string; back?: Href; children: ReactNode; footer?: ReactNode; onRefresh?: () => Promise<void>;
}) {
  const content = <>
    <View style={styles.heading}>
      {back && <Pressable accessibilityRole="button" onPress={() => router.canGoBack() ? router.back() : router.replace(back)} style={styles.back}>
        <AppSymbol name="back" color={palette.primaryDeep} size={20} />
        <Text style={styles.actionText}>Back</Text>
      </Pressable>}
      <Text accessibilityRole="header" style={styles.title}>{title}</Text>
      {!!subtitle && <Text style={styles.muted}>{subtitle}</Text>}
    </View>
    {children}
  </>;
  return <SafeAreaView style={styles.page}>
    {onRefresh
      ? <RefreshableScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content} onRefresh={onRefresh}>{content}</RefreshableScrollView>
      : <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>{content}</ScrollView>}
    {footer && <View style={styles.footer}><View style={styles.footerContent}>{footer}</View></View>}
  </SafeAreaView>;
}

export function AccountRow({ title, detail, icon, onPress, expanded }: {
  title: string; detail?: string; icon: AppSymbolName; onPress: () => void; expanded?: boolean;
}) {
  return <Pressable accessibilityRole="button" accessibilityState={{ expanded }} onPress={onPress}
    style={({ pressed }) => [styles.row, pressed && styles.pressed]}>
    <View style={styles.icon}><AppSymbol name={icon} color={palette.primaryDeep} size={22} /></View>
    <View style={styles.flex}>
      <Text style={styles.label}>{title}</Text>
      {!!detail && <Text style={styles.muted}>{detail}</Text>}
    </View>
    <AppSymbol name={expanded === undefined ? 'chevron' : expanded ? 'up' : 'down'} color={palette.secondary} size={20} />
  </Pressable>;
}

export function AccountAction({ label, onPress, disabled, selected, kind = 'secondary' }: {
  label: string; onPress: () => void; disabled?: boolean; selected?: boolean; kind?: 'primary' | 'secondary' | 'danger';
}) {
  return <Pressable accessibilityRole="button" accessibilityState={{ disabled, selected }} onPress={onPress} disabled={disabled}
    style={({ pressed }) => [styles.action, kind === 'primary' && styles.primary, (pressed || disabled) && styles.dimmed]}>
    <Text style={[styles.actionText, kind === 'primary' && styles.inverse, kind === 'danger' && styles.danger]}>{label}</Text>
  </Pressable>;
}

export function AccountField({ label, ...props }: TextInputProps & { label: string }) {
  return <View style={styles.field}>
    <Text style={styles.label}>{label}</Text>
    <TextInput {...props} accessibilityLabel={label} placeholderTextColor={palette.secondary} style={styles.input} />
  </View>;
}

export function AccountError({ message }: { message: string }) {
  return message ? <Text accessibilityRole="alert" style={styles.error}>{message}</Text> : null;
}

export const accountStyles = StyleSheet.create({
  card: { backgroundColor: palette.surface, borderColor: palette.border, borderWidth: 1, borderRadius: radius.md, padding: spacing.lg, gap: spacing.md },
  list: { backgroundColor: palette.surface, borderColor: palette.border, borderWidth: 1, borderRadius: radius.md, overflow: 'hidden' },
  divider: { height: 1, backgroundColor: palette.border, marginHorizontal: spacing.lg },
  section: { gap: spacing.sm },
  sectionTitle: { color: palette.ink, fontSize: 18, fontWeight: '700' },
  label: { color: palette.ink, fontSize: 15, fontWeight: '600' },
  muted: { color: palette.secondary, fontSize: 13, lineHeight: 19 },
  flex: { flex: 1, minWidth: 0, gap: 3 },
  inline: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
});
const styles = StyleSheet.create({
  ...accountStyles,
  page: { flex: 1, backgroundColor: palette.background },
  content: { width: '100%', maxWidth: 720, alignSelf: 'center', padding: spacing.xl, paddingBottom: spacing.xxxl, gap: spacing.xl },
  heading: { gap: spacing.xs },
  title: { color: palette.ink, fontSize: 27, fontWeight: '800' },
  back: { minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, alignSelf: 'flex-start' },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, padding: spacing.md, minHeight: 65 },
  icon: { width: 38, height: 38, alignItems: 'center', justifyContent: 'center', borderRadius: radius.sm, backgroundColor: palette.primarySoft },
  action: { minHeight: 46, paddingHorizontal: spacing.lg, paddingVertical: spacing.sm, justifyContent: 'center', alignItems: 'center', borderRadius: radius.sm, backgroundColor: palette.primarySoft },
  actionText: { color: palette.primaryDeep, fontSize: 14, fontWeight: '700', textAlign: 'center' },
  primary: { backgroundColor: palette.primaryDeep },
  inverse: { color: palette.surface },
  danger: { color: '#A62925' },
  dimmed: { opacity: 0.55 },
  pressed: { backgroundColor: palette.primarySoft },
  field: { gap: spacing.sm },
  input: { minHeight: 48, borderWidth: 1, borderColor: palette.border, borderRadius: radius.sm, paddingHorizontal: spacing.md, backgroundColor: palette.background, color: palette.ink, fontFamily: appFontFamily, fontSize: 15 },
  error: { color: '#A62925', backgroundColor: '#FCEBE9', padding: spacing.md, borderRadius: radius.sm },
  footer: { borderTopWidth: 1, borderColor: palette.border, backgroundColor: palette.surface },
  footerContent: { width: '100%', maxWidth: 720, alignSelf: 'center', paddingHorizontal: spacing.xl, paddingVertical: spacing.md, gap: spacing.sm },
});
