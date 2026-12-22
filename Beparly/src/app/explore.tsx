import { router, type Href } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import type { AppSymbolName } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { AccountAction, AccountError, AccountPage, AccountRow, accountStyles as ui, teamGrants } from '@/features/auth/account-ui';
import { useAuth } from '@/features/auth/auth-context';
import { ProfileCard } from '@/features/auth/profile-card';

export default function AccountScreen() {
  const { session, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!session) return null;

  const account = session.account;
  const owner = account?.role === 'owner';
  const grants = account?.permissions ?? [];
  const canViewTeam = owner || grants.some(grant => teamGrants.includes(grant));
  const shortcuts: { title: string; icon: AppSymbolName; href: Href; visible: boolean }[] = [
    { title: 'Purchases', icon: 'purchase', href: '/purchases', visible: grants.includes('purchases.view') },
    { title: 'Money', icon: 'money', href: '/money', visible: grants.some(grant => grant.startsWith('money.')) },
    { title: 'Reports', icon: 'reports', href: '/reports', visible: grants.some(grant => grant.startsWith('reports.') || grant === 'dues.customer_view' || grant === 'dues.supplier_view') },
    { title: 'Contacts', icon: 'parties', href: '/contacts', visible: grants.some(grant => grant.startsWith('contacts.') && grant.endsWith('_view')) },
  ];
  const employeeShortcuts = account?.role === 'employee' ? shortcuts.filter(item => item.visible) : [];

  async function logout() {
    setBusy(true);
    setError('');
    try { await signOut(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not sign out.'); }
    finally { setBusy(false); }
  }

  return <AccountPage title="Account" subtitle={account?.business.name} back="/">
    <ProfileCard role={account ? owner ? 'Business owner' : 'Employee' : undefined} />
    {account ? <>
      {canViewTeam && <View style={ui.section}>
        <Text accessibilityRole="header" style={ui.sectionTitle}>Team management</Text>
        <View style={ui.list}>
          <AccountRow title="Employees" detail="Invite employees, assign roles and manage sign-in access" icon="parties"
            onPress={() => router.push('./team')} />
          {owner && <>
            <View style={ui.divider} />
            <AccountRow title="Role permissions" detail="Choose what each role can see and do" icon="listSelect"
              onPress={() => router.push('./role-permissions')} />
          </>}
        </View>
      </View>}
      <View style={ui.section}>
        <Text accessibilityRole="header" style={ui.sectionTitle}>Your shops</Text>
        <View style={ui.list}>
          <AccountRow title="Switch business profile" icon="transfer" onPress={() => router.push('/?businessPicker=1')} />
          {session.businesses.map(business => <View key={business.id}>
            <View style={ui.divider} />
            <AccountRow title={business.name} detail={business.role === 'owner' ? 'Manage shop' : 'View shop'} icon="location"
              onPress={() => router.push({ pathname: '/business-settings', params: { businessId: String(business.id) } })} />
          </View>)}
          {session.businesses.some(business => business.role === 'owner') && <>
            <View style={ui.divider} />
            <AccountRow title="Create a new shop" icon="plus" onPress={() => router.push('/businesses/new')} />
          </>}
        </View>
      </View>
      {employeeShortcuts.length > 0 && <View style={ui.section}>
        <Text accessibilityRole="header" style={ui.sectionTitle}>Work shortcuts</Text>
        <View style={ui.list}>
          {employeeShortcuts.map((item, index) => <View key={item.title}>
            {index > 0 && <View style={ui.divider} />}
            <AccountRow title={item.title} icon={item.icon} onPress={() => router.push(item.href)} />
          </View>)}
        </View>
      </View>}
    </> : <Text style={ui.muted}>Ask your administrator for an invitation to join a shop.</Text>}
    <View style={ui.list}>
      <AccountRow title="Change password" detail="Request administrator approval for your account" icon="account" onPress={() => router.push('/password-change')} />
      <View style={ui.divider} />
      <AccountRow title="Enter team verification code" icon="account" onPress={() => router.push('/register')} />
    </View>
    <AccountError message={error} />
    <AccountAction kind="danger" label={busy ? 'Signing out…' : 'Sign out'} disabled={busy} onPress={() => void logout()} />
  </AccountPage>;
}
