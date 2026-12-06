import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, Switch, Text as NativeText } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Button, Input, Text, XStack, YStack } from 'tamagui';

import { useAuth } from '@/features/auth/auth-context';
import { ProfileCard } from '@/features/auth/profile-card';
import { api, Employee, TeamRole } from '@/services/api';

const green = '#00B8A9';
const ink = '#15211F';
const muted = '#788580';
const permissionGroups: Record<string, string> = {
  team: 'Team', sales: 'Sales', quotations: 'Quotations', purchases: 'Purchases',
  stock: 'Stock', catalog: 'Products', contacts: 'Contacts', money: 'Money',
  dues: 'Dues', reports: 'Reports', settings: 'Settings', audit: 'Audit',
  attachments: 'Attachments', media: 'Media',
};
const starterRoles = [
  ['Cashier', ['sales.view_own', 'sales.post', 'sales.checkout_payment', 'sales.print']],
  ['Sales manager', ['sales.view_all', 'sales.post', 'sales.checkout_payment', 'sales.collect', 'sales.print',
    'sales.discount', 'quotations.view', 'quotations.draft', 'quotations.issue', 'quotations.status',
    'quotations.duplicate', 'quotations.convert', 'quotations.print']],
  ['Stockkeeper', ['catalog.view', 'catalog.create', 'catalog.edit', 'catalog.categories', 'catalog.variants',
    'catalog.packaging', 'catalog.batches', 'stock.view', 'stock.movements', 'stock.receive', 'stock.transfer']],
  ['Purchasing officer', ['purchases.view', 'purchases.draft', 'purchases.complete',
    'purchases.suppliers_view', 'purchases.suppliers_edit', 'purchases.print']],
  ['Accountant', ['money.balances', 'money.history', 'money.ledger', 'money.in', 'money.out',
    'money.expense', 'money.transfer', 'reports.financial', 'dues.customer_view', 'dues.supplier_view']],
  ['Team manager', ['team.view', 'team.invite', 'team.assign', 'team.suspend']],
] as const;

export default function AccountScreen() {
  const { session, signOut } = useAuth();
  const isOwner = session?.account?.role === 'owner';
  const grants = session?.account?.permissions;
  const canAssign = isOwner || !!grants?.includes('team.assign');
  const canSuspend = isOwner || !!grants?.includes('team.suspend');
  const canInvite = isOwner || !!grants?.includes('team.invite');
  const canChangePhone = isOwner || !!grants?.includes('team.change_phone');
  const canViewTeam = canAssign || canSuspend || canInvite || canChangePhone || !!grants?.includes('team.view');
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(false);
  const [refreshCount, setRefreshCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [savingPermissionFor, setSavingPermissionFor] = useState<number | null>(null);
  const [roles, setRoles] = useState<TeamRole[]>([]);
  const [editingRole, setEditingRole] = useState<TeamRole | null>(null);
  const [roleName, setRoleName] = useState('');
  const [rolePermissions, setRolePermissions] = useState<string[]>([]);
  const [permissionCatalog, setPermissionCatalog] = useState<string[]>([]);
  const [permissionGroup, setPermissionGroup] = useState('sales');
  const [savingRole, setSavingRole] = useState(false);
  const [rolePicker, setRolePicker] = useState<number | null>(null);
  const [phoneRequestFor, setPhoneRequestFor] = useState<number | null>(null);
  const [verificationPhone, setVerificationPhone] = useState('');
  const [inviteRole, setInviteRole] = useState<number | null>(null);
  const [sendingVerification, setSendingVerification] = useState(false);
  const [verificationMessage, setVerificationMessage] = useState('');
  const [invitations, setInvitations] = useState<{ id: number; phone: string; role: string; status: string }[]>([]);
  const customRoles = roles.filter(role => !role.preserves_legacy_access);

  useEffect(() => {
    let active = true;
    const timeout = setTimeout(() => {
      setEmployees([]);
      setRoles([]);
      setEditingRole(null);
      setRoleName('');
      setRolePermissions([]);
      setPermissionCatalog([]);
      setRolePicker(null);
      setPhoneRequestFor(null);
      setVerificationPhone('');
      setInviteRole(null);
      setVerificationMessage('');
      setInvitations([]);
      if (!session?.account || !canViewTeam) {
        setLoading(false);
        return;
      }
      setLoading(true);
      void api.employees(session.token, session.account.business.id)
        .then((result) => {
          if (!active) return;
          setEmployees(result.employees);
          setError('');
        })
        .catch((cause) => {
          if (active) setError(cause instanceof Error ? cause.message : 'Could not load employees.');
        })
        .finally(() => { if (active) setLoading(false); });
      if (canAssign || canInvite) void api.teamRoles(session.token, session.account.business.id)
        .then(result => {
          if (!active) return;
          setRoles(result.roles);
          setPermissionCatalog(result.permissions);
        })
        .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load roles.'); });
      if (canInvite) void api.teamInvitations(session.token, session.account.business.id)
        .then(result => { if (active) setInvitations(result.invitations); })
        .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load invitations.'); });
    }, 0);
    return () => { active = false; clearTimeout(timeout); };
  }, [session, refreshCount, canViewTeam, canAssign, canInvite]);

  if (!session) return null;
  const { account, token } = session;

  if (!account) return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#F6F8F7' }}>
      <YStack padding={22} gap={18}>
        <Text color={ink} fontSize={25} fontWeight="700">Account</Text>
        <ProfileCard />
        <Button onPress={() => router.push('/register')}>Enter team verification code</Button>
        <Text color={muted} fontSize={13}>Ask your administrator to assign you to a business.</Text>
        {!!error && <Text color="#A62925" fontSize={13}>{error}</Text>}
        <Button backgroundColor="#E5F8F4" onPress={() => router.push('/')}><Text color={green} fontWeight="600">Go to Home</Text></Button>
        <Button backgroundColor="white" onPress={logout} disabled={busy}><Text color="#A62925" fontWeight="600">Sign out</Text></Button>
      </YStack>
    </SafeAreaView>
  );

  async function logout() {
    setBusy(true);
    setError('');
    try { await signOut(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not sign out.'); }
    finally { setBusy(false); }
  }

  async function setLocationPermission(employee: Employee, enabled: boolean) {
    if (!account) return;
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setLocationPermission(token, account.business.id, employee.id, enabled);
      setEmployees((current) => current.map((item) => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update location access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function setStockPermission(employee: Employee, enabled: boolean) {
    if (!account) return;
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setStockPermission(token, account.business.id, employee.id, enabled);
      setEmployees((current) => current.map((item) => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update stock access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function setPurchasePermission(employee: Employee, enabled: boolean) {
    if (!account) return;
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setPurchasePermission(token, account.business.id, employee.id, enabled);
      setEmployees(current => current.map(item => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update purchase access.');
    } finally { setSavingPermissionFor(null); }
  }

  async function setEmployeeStatus(employee: Employee, enabled: boolean) {
    if (!account) return;
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setEmployeeStatus(token, account.business.id, employee.id, enabled);
      setEmployees(current => current.map(item => item.id === result.id ? { ...item, is_active: result.is_active } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not change business access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  function editRole(role: TeamRole | null) {
    setEditingRole(role);
    setRoleName(role?.name ?? '');
    setRolePermissions(role?.permissions ?? []);
  }

  async function saveRole(businessId: number) {
    setSavingRole(true);
    setError('');
    try {
      const { role } = await api.saveTeamRole(token, businessId, {
        name: roleName.trim(), permissions: rolePermissions,
      }, editingRole ?? undefined);
      setRoles(current => [...current.filter(item => item.id !== role.id), role]);
      editRole(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the role.');
    } finally {
      setSavingRole(false);
    }
  }

  async function deleteRole(businessId: number, role: TeamRole) {
    setSavingRole(true);
    setError('');
    try {
      await api.deleteTeamRole(token, businessId, role.id);
      setRoles(current => current.filter(item => item.id !== role.id));
      editRole(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not delete the role.');
    } finally {
      setSavingRole(false);
    }
  }

  async function assignRole(businessId: number, employee: Employee, role: TeamRole) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.assignTeamRole(token, businessId, employee.id, role.id);
      setEmployees(current => current.map(item => item.id === result.id
        ? { ...item, team_role_id: result.team_role_id, uses_legacy_access: false } : item));
      setRolePicker(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not assign the role.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function sendVerification(businessId: number) {
    setSendingVerification(true);
    setError('');
    setVerificationMessage('');
    try {
      const result = phoneRequestFor !== null
        ? await api.requestTeamPhoneChange(token, businessId, phoneRequestFor, verificationPhone.trim())
        : inviteRole !== null ? await api.inviteEmployee(token, businessId, verificationPhone.trim(), inviteRole) : null;
      if (!result) return;
      setVerificationPhone('');
      setPhoneRequestFor(null);
      setVerificationMessage(result.delivery === 'manual'
        ? `Give this one-time code directly to the employee. It expires in 30 minutes.\n${result.code}`
        : 'Verification code sent. It expires in 30 minutes.');
      if (phoneRequestFor === null) {
        void api.teamInvitations(token, businessId).then(result => setInvitations(result.invitations)).catch(() => {});
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not send a verification code.');
    } finally {
      setSendingVerification(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: '#F8FAF9' }}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ alignItems: 'center', paddingBottom: 110 }} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => setRefreshCount((count) => count + 1)} />}>
        <YStack width="100%" maxWidth={600} paddingHorizontal={22} paddingTop={26} gap={22}>
          <YStack gap={3}>
            <Text color={ink} fontSize={28} fontWeight="700">Account & team</Text>
            <Text color={muted} fontSize={14}>Manage who can sign in to {account.business.name}.</Text>
          </YStack>

          <Button height={44} borderRadius={12} backgroundColor="#E0F3EA" onPress={() => router.push('/?businessPicker=1')}>
            <Text color={green} fontSize={14} fontWeight="700">Switch business profile</Text>
          </Button>

          <YStack gap={8}>
            <Text color={ink} fontSize={20} fontWeight="700">Your shops</Text>
            {session.businesses.map((business) => (
              <Button key={business.id} height={52} justifyContent="space-between" backgroundColor="white" borderWidth={1} borderColor="#E2EAE4"
                onPress={() => router.push({ pathname: '/business-settings', params: { businessId: String(business.id) } })}>
                <Text color={ink} fontWeight="700">{business.name}</Text>
                <Text color={green}>{business.role === 'owner' ? 'Manage' : 'View'}</Text>
              </Button>
            ))}
            {session.businesses.some((business) => business.role === 'owner') && <Button height={48} backgroundColor="#E0F3EA"
              onPress={() => router.push('/businesses/new')}>
              <Text color={green} fontWeight="700">Create a new shop</Text>
            </Button>}
          </YStack>

          <ProfileCard role={account.role === 'owner' ? 'Business owner' : 'Employee'} />
          <Button onPress={() => router.push('/register')}>Enter team verification code</Button>
          {account.role === 'employee' && account.permissions?.includes('purchases.view') && (
            <Button onPress={() => router.push('/purchases')}>Purchases</Button>
          )}
          {account.role === 'employee' && account.permissions?.some(permission => permission.startsWith('money.')) && (
            <Button onPress={() => router.push('/money')}>Money</Button>
          )}
          {account.role === 'employee' && account.permissions?.some(permission => permission.startsWith('reports.')
            || permission === 'dues.customer_view' || permission === 'dues.supplier_view') && (
            <Button onPress={() => router.push('/reports')}>Reports</Button>
          )}
          {account.role === 'employee' && account.permissions?.some(permission => permission.startsWith('contacts.') && permission.endsWith('_view')) && (
            <Button onPress={() => router.push('/contacts')}>Contacts</Button>
          )}

          {canViewTeam && (
            <YStack gap={14}>
              {isOwner && <YStack gap={8}>
                <Text color={ink} fontSize={20} fontWeight="700">Team roles</Text>
                {roles.map(role => (
                  <Button key={role.id} onPress={() => editRole(role)} disabled={savingRole || role.preserves_legacy_access}>{role.name}</Button>
                ))}
                {!editingRole && permissionCatalog.length > 0 && (
                  <ScrollView horizontal keyboardShouldPersistTaps="handled">
                    <XStack gap={8}>{starterRoles.map(([name, permissions]) => (
                      <Button key={name} disabled={savingRole} onPress={() => {
                        setRoleName(name);
                        setRolePermissions(permissions.filter(permission => permissionCatalog.includes(permission)));
                      }}>{name}</Button>
                    ))}</XStack>
                  </ScrollView>
                )}
                <Text color={ink} fontWeight="600">{editingRole ? 'Edit role' : 'Create role'}</Text>
                <Input value={roleName} onChangeText={setRoleName} placeholder="Role name"
                  accessibilityLabel="Role name" maxLength={100} />
                <ScrollView horizontal keyboardShouldPersistTaps="handled">
                  <XStack gap={8}>{Object.entries(permissionGroups)
                    .filter(([group]) => permissionCatalog.some(grant => grant.startsWith(`${group}.`)))
                    .map(([group, label]) => (
                      <Button key={group} accessibilityState={{ selected: group === permissionGroup }}
                        onPress={() => setPermissionGroup(group)} backgroundColor={group === permissionGroup ? '#DDF3EF' : 'white'}>
                        {label} ({rolePermissions.filter(grant => grant.startsWith(`${group}.`)).length})
                      </Button>
                    ))}</XStack>
                </ScrollView>
                {permissionCatalog.filter(permission => permission.startsWith(`${permissionGroup}.`)).map(permission => {
                  const labels: Record<string, string> = {
                    'team.suspend': 'Suspend and reactivate employees',
                    'team.assign': 'Assign employee roles',
                    'team.view': 'View employees',
                    'team.invite': 'Invite employees',
                    'team.change_phone': 'Start employee phone changes',
                    'money.balances': 'View money account balances',
                    'money.history': 'View money transactions and expenses',
                    'money.ledger': 'View account ledgers',
                    'money.in': 'Record money in',
                    'money.out': 'Record money out',
                    'money.expense': 'Record expenses',
                    'money.transfer': 'Transfer money between accounts',
                    'money.manage_accounts': 'Create money accounts',
                    'money.manage_categories': 'Manage income and expense categories',
                    'money.reverse': 'Reverse money transactions',
                    'reports.financial': 'View financial reports and stock valuation',
                    'reports.sales': 'View business sales reports',
                    'reports.stock': 'View current stock reports',
                    'reports.purchases': 'View purchase reports',
                    'dues.customer_view': 'View customer dues',
                    'dues.supplier_view': 'View supplier dues',
                    'dues.customer_reschedule': 'Reschedule customer dues',
                    'dues.supplier_reschedule': 'Reschedule supplier dues',
                    'sales.view_own': 'View only own sales history',
                    'sales.view_all': 'View all sales history',
                    'sales.post': 'Post sales',
                    'sales.checkout_payment': 'Take payment at checkout',
                    'sales.collect': 'Collect payments on existing sales',
                    'sales.refund': 'Record customer refunds',
                    'sales.cancel': 'Cancel draft sales',
                    'sales.credit': 'Issue sales return credits',
                    'sales.receive_return': 'Receive returned goods',
                    'sales.return_disposition': 'Decide what happens to inspected returns',
                    'stock.locations': 'Manage shops and warehouses',
                    'stock.receive': 'Receive stock manually',
                    'stock.transfer': 'Transfer stock',
                    'stock.adjust': 'Adjust stock',
                    'stock.waste': 'Record stock waste',
                    'stock.tracking': 'Change stock tracking mode',
                    'stock.view': 'View stock quantities',
                    'stock.movements': 'View stock movement history',
                    'catalog.create': 'Create products',
                    'catalog.edit': 'Edit products and product images',
                    'catalog.categories': 'Manage product categories',
                    'catalog.variants': 'Manage product variants and attributes',
                    'catalog.packaging': 'Manage packaging units',
                    'catalog.batches': 'Manage product batches',
                    'catalog.barcode': 'Assign legacy barcodes',
                    'catalog.view': 'View the product catalog',
                    'catalog.cost': 'View product costs and inventory value',
                    'catalog.prices': 'Change product prices',
                    'catalog.archive': 'Archive or restore products',
                    'catalog.print': 'Print product labels',
                    'catalog.share': 'Share product labels',
                    'media.view': 'View media library',
                    'media.upload': 'Upload media',
                    'media.delete': 'Delete media',
                    'media.attach': 'Attach media to records',
                    'attachments.view': 'View record attachments',
                    'attachments.upload': 'Add record attachments',
                    'contacts.customer_view': 'View customers',
                    'contacts.customer_create': 'Create customers',
                    'contacts.customer_edit': 'Edit customers',
                    'contacts.customer_statement': 'View customer statements and balances',
                    'contacts.supplier_view': 'View supplier contacts',
                    'contacts.supplier_create': 'Create supplier contacts',
                    'contacts.supplier_edit': 'Edit supplier contacts',
                    'contacts.supplier_statement': 'View supplier statements and balances',
                    'audit.view': 'View audit history',
                    'settings.business': 'Edit business profile and logo',
                    'settings.print': 'Edit document and print settings',
                    'settings.inventory': 'Edit inventory settings',
                    'purchases.view': 'View purchases',
                    'purchases.draft': 'Create and edit purchase drafts',
                    'purchases.complete': 'Complete purchases',
                    'purchases.cancel': 'Cancel purchases',
                    'purchases.payment': 'Record supplier payments and settlements',
                    'purchases.notes': 'Add purchase notes',
                    'purchases.print': 'Print purchase documents',
                    'purchases.share': 'Share purchase documents',
                    'purchases.suppliers_view': 'View suppliers',
                    'purchases.suppliers_edit': 'Add and edit suppliers',
                    'quotations.view': 'View quotations',
                    'quotations.draft': 'Create and edit quotation drafts',
                    'quotations.issue': 'Issue quotations',
                    'quotations.status': 'Change quotation status',
                    'quotations.duplicate': 'Duplicate quotations',
                    'quotations.convert': 'Convert quotations to checkout',
                    'quotations.print': 'Print quotations',
                    'quotations.share': 'Share quotations',
                    'sales.discount': 'Apply sales discounts',
                    'sales.price_override': 'Override sales unit prices',
                    'sales.notes': 'Add sales notes',
                    'sales.print': 'Print sales documents',
                    'sales.share': 'Share or export sales documents',
                  };
                  const label = labels[permission];
                  if (!label) return null;
                  return (
                    <XStack key={permission} alignItems="center" justifyContent="space-between">
                      <Text color={ink} flex={1}>{label}</Text>
                      <Switch accessibilityLabel={label} value={rolePermissions.includes(permission)}
                        onValueChange={enabled => setRolePermissions(current => enabled
                          ? [...new Set([...current.filter(item => !permission.startsWith('sales.view_') || !item.startsWith('sales.view_')), permission])]
                          : current.filter(item => item !== permission))}
                        disabled={savingRole} />
                    </XStack>
                  );
                })}
                {editingRole && <Text color={muted}>{employees.filter(item => item.team_role_id === editingRole.id).length} employees assigned</Text>}
                <Button onPress={() => void saveRole(account.business.id)}
                  disabled={savingRole || !roleName.trim()}>{savingRole ? 'Saving…' : 'Save role'}</Button>
                {editingRole && <Button onPress={() => editRole(null)} disabled={savingRole}>Cancel edit</Button>}
                {editingRole && !employees.some(item => item.team_role_id === editingRole.id) && (
                  <Button onPress={() => void deleteRole(account.business.id, editingRole)} disabled={savingRole}>Delete unused role</Button>
                )}
              </YStack>}
              {(canInvite || phoneRequestFor !== null) && (
                <YStack gap={8}>
                  <Text color={ink} fontWeight="700">{phoneRequestFor === null ? 'Invite employee' : 'Change employee login phone'}</Text>
                  {phoneRequestFor === null ? customRoles.map(role => (
                    <Button key={role.id} onPress={() => setInviteRole(role.id)}
                      accessibilityState={{ selected: inviteRole === role.id }}>
                      {inviteRole === role.id ? 'Selected · ' : ''}{role.name}
                    </Button>
                  )) : <Text color={muted}>This changes how the employee signs in to every business. They must confirm with their current password and the one-time code.</Text>}
                  <Input value={verificationPhone} onChangeText={setVerificationPhone} keyboardType="phone-pad"
                    accessibilityLabel="Employee phone number" placeholder="Employee phone number" />
                  <Button disabled={sendingVerification || !verificationPhone.trim() || (phoneRequestFor === null && inviteRole === null)}
                    onPress={() => void sendVerification(account.business.id)}>Create verification code</Button>
                  {phoneRequestFor !== null && <Button onPress={() => { setPhoneRequestFor(null); setVerificationPhone(''); }}>Cancel phone change</Button>}
                </YStack>
              )}
              {!!verificationMessage && <NativeText selectable style={{ color: ink }}>{verificationMessage}</NativeText>}
              {canInvite && invitations.some(invitation => invitation.status === 'pending') && <YStack gap={4}>
                <Text color={ink} fontWeight="700">Pending invitations</Text>
                {invitations.filter(invitation => invitation.status === 'pending').map(invitation => (
                  <Text key={invitation.id} color={muted}>{invitation.phone} · {invitation.role}</Text>
                ))}
              </YStack>}
              <XStack alignItems="center" justifyContent="space-between">
                <YStack gap={2}>
                  <Text color={ink} fontSize={20} fontWeight="700">Employees</Text>
                  <Text color={muted} fontSize={13}>A separate sign-in for each person</Text>
                </YStack>
              </XStack>


              {loading ? <ActivityIndicator color={green} /> : employees.length === 0 ? (
                <YStack backgroundColor="white" borderRadius={18} padding={20} borderWidth={1} borderColor="#E2EAE4" gap={5}>
                  <Text color={ink} fontSize={15} fontWeight="700">No employees yet</Text>
                  <Text color={muted} fontSize={13}>Ask your administrator to add employees.</Text>
                </YStack>
              ) : employees.map((employee) => (
                <YStack key={employee.id} backgroundColor="white" borderRadius={16} borderWidth={1} borderColor="#E2EAE4" padding={16} gap={12}>
                  <XStack alignItems="center" gap={12}>
                    <YStack width={38} height={38} borderRadius={19} backgroundColor="#E0F3EA" alignItems="center" justifyContent="center">
                      <Text color={green} fontWeight="700">{(employee.name || employee.phone).charAt(0).toUpperCase()}</Text>
                    </YStack>
                    <YStack gap={2}>
                      <Text color={ink} fontSize={15} fontWeight="700">{employee.name || employee.phone}</Text>
                      {!!employee.name && <Text color={muted} fontSize={12}>{employee.phone}</Text>}
                    </YStack>
                  </XStack>
                  {canChangePhone && employee.is_active && (employee.can_manage ?? isOwner) && (
                    <Button disabled={sendingVerification} onPress={() => { setPhoneRequestFor(employee.id); setVerificationPhone(''); }}>
                      Change login phone
                    </Button>
                  )}
                  {canAssign && (employee.can_manage ?? isOwner) && !!customRoles.length && (
                    <YStack gap={6}>
                      <Button disabled={savingPermissionFor !== null}
                        onPress={() => setRolePicker(rolePicker === employee.id ? null : employee.id)}>
                        {roles.find(role => role.id === employee.team_role_id)?.name ?? 'Assign role'}
                      </Button>
                      {rolePicker === employee.id && customRoles.map(role => (
                        <Button key={role.id} disabled={savingPermissionFor !== null || employee.team_role_id === role.id}
                          onPress={() => void assignRole(account.business.id, employee, role)}>
                          Assign {role.name}
                        </Button>
                      ))}
                    </YStack>
                  )}
                  {employee.is_active !== undefined && (
                    <XStack alignItems="center" justifyContent="space-between" paddingTop={10} borderTopWidth={1} borderTopColor="#EEF1EE">
                      <YStack flex={1} paddingRight={10}>
                        <Text color={ink} fontSize={13} fontWeight="600">Business access</Text>
                        <Text color={muted} fontSize={12}>{employee.is_active ? 'Active' : 'Suspended'}</Text>
                      </YStack>
                      <Switch accessibilityLabel={`Business access for ${employee.name || employee.phone}`}
                        value={employee.is_active}
                        disabled={savingPermissionFor !== null || !canSuspend || !(employee.can_manage ?? isOwner)}
                        onValueChange={value => void setEmployeeStatus(employee, value)}
                        trackColor={{ false: '#DCE5DF', true: '#8FD7C8' }} />
                    </XStack>
                  )}
                  {isOwner && employee.uses_legacy_access !== false && <>
                  <XStack alignItems="center" justifyContent="space-between" paddingTop={10} borderTopWidth={1} borderTopColor="#EEF1EE">
                    <YStack flex={1} paddingRight={10}>
                      <Text color={ink} fontSize={13} fontWeight="600">Manage shops & warehouses</Text>
                      <Text color={muted} fontSize={12}>Add, edit or deactivate locations</Text>
                    </YStack>
                    <Switch
                      accessibilityLabel={`Allow ${employee.name || employee.phone} to manage locations`}
                      value={employee.can_manage_locations}
                      disabled={savingPermissionFor !== null}
                      onValueChange={(value) => void setLocationPermission(employee, value)}
                      trackColor={{ false: '#DCE5DF', true: '#8FD7C8' }}
                      thumbColor={employee.can_manage_locations ? green : '#FFFFFF'}
                    />
                  </XStack>
                  <XStack alignItems="center" justifyContent="space-between" paddingTop={10} borderTopWidth={1} borderTopColor="#EEF1EE">
                    <YStack flex={1} paddingRight={10}>
                      <Text color={ink} fontSize={13} fontWeight="600">Post stock changes</Text>
                      <Text color={muted} fontSize={12}>Transfer, adjust or record waste when available</Text>
                    </YStack>
                    <Switch
                      accessibilityLabel={`Allow ${employee.name || employee.phone} to post stock changes`}
                      value={employee.can_post_stock}
                      disabled={savingPermissionFor !== null}
                      onValueChange={(value) => void setStockPermission(employee, value)}
                      trackColor={{ false: '#DCE5DF', true: '#8FD7C8' }}
                      thumbColor={employee.can_post_stock ? green : '#FFFFFF'}
                    />
                  </XStack>
                  <XStack alignItems="center" justifyContent="space-between" paddingTop={10} borderTopWidth={1} borderTopColor="#EEF1EE">
                    <YStack flex={1} paddingRight={10}>
                      <Text color={ink} fontSize={13} fontWeight="600">Can manage purchases</Text>
                      <Text color={muted} fontSize={12}>Suppliers, purchases and supplier payments</Text>
                    </YStack>
                    <Switch accessibilityLabel={`Allow ${employee.name || employee.phone} to manage purchases`}
                      value={employee.can_manage_purchases} disabled={savingPermissionFor !== null}
                      onValueChange={value => void setPurchasePermission(employee, value)}
                      trackColor={{ false: '#DCE5DF', true: '#8FD7C8' }}
                      thumbColor={employee.can_manage_purchases ? green : '#FFFFFF'} />
                  </XStack>
                  </>}
                </YStack>
              ))}
            </YStack>
          )}

          {!!error && <YStack backgroundColor="#FCEBE9" borderRadius={12} padding={12}><Text color="#A62925" fontSize={13}>{error}</Text></YStack>}

          <Button height={48} borderRadius={14} backgroundColor="white" borderWidth={1} borderColor="#DCE5DF" onPress={logout} disabled={busy}>
            <Text color="#A62925" fontSize={15} fontWeight="700">Sign out</Text>
          </Button>
        </YStack>
      </ScrollView>
    </SafeAreaView>
  );
}
