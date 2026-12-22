import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, StyleSheet, Switch, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import { palette, radius, spacing } from '@/constants/design-system';
import { AccountAction, AccountError, AccountField, AccountPage, AccountRow, accountStyles as ui, teamGrants } from '@/features/auth/account-ui';
import { useAuth } from '@/features/auth/auth-context';
import { api, type Employee, type StockLocation, type TeamRole } from '@/services/api';

export default function TeamScreen() {
  const { session } = useAuth();
  const account = session?.account;
  if (!session || !account || (account.role !== 'owner' && !account.permissions?.some(grant => teamGrants.includes(grant)))) {
    return <AccountPage title="Employees" back="/explore"><Text style={ui.muted}>You don’t have access to manage this team.</Text></AccountPage>;
  }
  return <Team key={account.business.id} token={session.token} account={account} />;
}

type TeamAccount = NonNullable<NonNullable<ReturnType<typeof useAuth>['session']>['account']>;

function Team({ token, account }: { token: string; account: TeamAccount }) {
  const businessId = account.business.id;
  const isOwner = account.role === 'owner';
  const canAssign = isOwner || !!account.permissions?.includes('team.assign');
  const canSuspend = isOwner || !!account.permissions?.includes('team.suspend');
  const canInvite = isOwner || !!account.permissions?.includes('team.invite');
  const canChangePhone = isOwner || !!account.permissions?.includes('team.change_phone');
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [shops, setShops] = useState<StockLocation[]>([]);
  const [roles, setRoles] = useState<TeamRole[]>([]);
  const [invitations, setInvitations] = useState<{ id: number; phone: string; role: string; status: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const [roleEditor, setRoleEditor] = useState<{ employeeId: number; roleId: number | null } | null>(null);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [savingPermissionFor, setSavingPermissionFor] = useState<number | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [phoneRequestFor, setPhoneRequestFor] = useState<number | null>(null);
  const [verificationPhone, setVerificationPhone] = useState('');
  const [inviteRole, setInviteRole] = useState<number | null>(null);
  const [sendingVerification, setSendingVerification] = useState(false);
  const [verificationMessage, setVerificationMessage] = useState('');
  const [verifiedEmployee, setVerifiedEmployee] = useState<number | null>(null);
  const customRoles = roles.filter(role => !role.preserves_legacy_access);
  const pendingInvitations = invitations.filter(invitation => invitation.status === 'pending');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    const results = await Promise.allSettled([
      api.employees(token, businessId).then(result => { setEmployees(result.employees); setLoaded(true); }),
      api.locations(token, businessId).then(result => setShops(result.locations.filter(location => location.type === 'shop' && location.is_active))),
      canAssign || canInvite ? api.teamRoles(token, businessId).then(result => setRoles(result.roles)) : undefined,
      canInvite ? api.teamInvitations(token, businessId).then(result => setInvitations(result.invitations)) : undefined,
    ]);
    const failure = results.find(result => result.status === 'rejected');
    if (failure) setError(failure.reason instanceof Error ? failure.reason.message : 'Could not load the team.');
    setLoading(false);
  }, [token, businessId, canAssign, canInvite]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));

  async function assignShop(employee: Employee, shopId: number | null) {
    if ((employee.assigned_shop_id ?? null) === shopId) return;
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.assignEmployeeShop(token, businessId, employee.id, shopId);
      setEmployees(current => current.map(item => item.id === result.id ? { ...item, assigned_shop_id: result.assigned_shop_id } : item));
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Could not assign the shop.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function setLocationPermission(employee: Employee, enabled: boolean) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setLocationPermission(token, businessId, employee.id, enabled);
      setEmployees((current) => current.map((item) => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update location access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function setStockPermission(employee: Employee, enabled: boolean) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setStockPermission(token, businessId, employee.id, enabled);
      setEmployees((current) => current.map((item) => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update stock access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function setPurchasePermission(employee: Employee, enabled: boolean) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setPurchasePermission(token, businessId, employee.id, enabled);
      setEmployees(current => current.map(item => item.id === employee.id ? { ...item, ...result.employee } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update purchase access.');
    } finally { setSavingPermissionFor(null); }
  }

  async function setEmployeeStatus(employee: Employee, enabled: boolean) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.setEmployeeStatus(token, businessId, employee.id, enabled);
      setEmployees(current => current.map(item => item.id === result.id ? { ...item, is_active: result.is_active } : item));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not change business access.');
    } finally {
      setSavingPermissionFor(null);
    }
  }

  async function assignRole(businessId: number, employee: Employee, role: TeamRole) {
    setSavingPermissionFor(employee.id);
    setError('');
    try {
      const result = await api.assignTeamRole(token, businessId, employee.id, role.id);
      setRoleEditor(null);
      setEmployees(current => current.map(item => item.id === result.id
        ? { ...item, team_role_id: result.team_role_id, uses_legacy_access: false } : item));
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
      setVerifiedEmployee(phoneRequestFor);
      setPhoneRequestFor(null);
      setInviteOpen(false);
      const expiry = new Date(result.expires_at).toLocaleString('en-BD', {
        day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Dhaka',
      });
      const codeName = phoneRequestFor ? 'Phone change code' : 'Invitation code';
      setVerificationMessage(result.delivery === 'manual'
        ? `Give this one-time code directly to the employee. Valid until ${expiry} (Bangladesh time).\n${result.code}`
        : `${codeName} sent. Valid until ${expiry} (Bangladesh time).`);
      if (phoneRequestFor === null) {
        void api.teamInvitations(token, businessId).then(result => setInvitations(result.invitations))
          .catch(() => setError('Verification code created. Refresh to see pending invitations.'));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not send a verification code.');
    } finally {
      setSendingVerification(false);
    }
  }


  function startVerification(employeeId: number | null) {
    setPhoneRequestFor(employeeId);
    setVerificationPhone('');
    setInviteRole(null);
    setVerificationMessage('');
    setError('');
    setInviteOpen(employeeId === null);
  }

  const changingPhone = phoneRequestFor !== null;
  const phoneEmployee = employees.find(employee => employee.id === phoneRequestFor);
  const showingForm = inviteOpen || changingPhone;
  const verificationNotice = verificationMessage ? <View style={[ui.card, styles.notice]}>
      <Text selectable accessibilityLiveRegion="polite" style={ui.label}>{verificationMessage}</Text>
    </View> : null;
  const verificationForm = showingForm ? <View style={ui.card}>
      <Text accessibilityRole="header" style={ui.sectionTitle}>{changingPhone ? 'Change login phone' : 'Invite employee'}</Text>
      {changingPhone && <Text style={ui.muted}>This changes {(phoneEmployee?.name || phoneEmployee?.phone || 'the employee') + '’s'} sign-in for every business. They’ll need their current password and the verification code.</Text>}
      {!changingPhone && customRoles.length === 0 ? <>
        <Text style={ui.muted}>An employee needs a role before you can invite them.</Text>
        {isOwner && <AccountAction label="Create a role" onPress={() => router.push('./role-permissions')} />}
      </> : <>
        <AccountField label={changingPhone ? 'New phone number' : 'Employee phone number'} value={verificationPhone}
          onChangeText={setVerificationPhone} placeholder="01XXXXXXXXX" keyboardType="phone-pad" editable={!sendingVerification} />
        {!changingPhone && <RoleChoices roles={customRoles} selected={inviteRole} disabled={sendingVerification} onSelect={role => setInviteRole(role.id)} />}
        <AccountAction kind="primary" label={sendingVerification ? 'Creating code…' : 'Create verification code'}
          disabled={sendingVerification || !verificationPhone.trim() || (!changingPhone && inviteRole === null)}
          onPress={() => void sendVerification(businessId)} />
      </>}
      <AccountAction label="Cancel" disabled={sendingVerification} onPress={() => { setPhoneRequestFor(null); setInviteOpen(false); }} />
    </View> : null;

  return <AccountPage title="Employees" subtitle={account.business.name} back="/explore" onRefresh={load}>
    {canInvite && !showingForm && <AccountAction kind="primary" label="Invite employee" onPress={() => startVerification(null)} />}
    {!changingPhone && <AccountError message={error} />}
    {verifiedEmployee === null && verificationNotice}
    {inviteOpen && verificationForm}
    <View style={ui.section}>
      <Text accessibilityRole="header" style={ui.sectionTitle}>Employee list</Text>
      {loading && !loaded ? <ActivityIndicator color={palette.primaryDeep} /> : !loaded ? <AccountAction label="Try again" onPress={() => void load()} />
        : employees.length === 0 ? <View style={ui.card}>
          <Text style={ui.label}>No employees yet</Text>
          <Text style={ui.muted}>{canInvite ? 'Invite an employee to give them a separate sign-in for this shop.' : 'Your administrator can invite employees to this shop.'}</Text>
        </View> : employees.map(employee => {
          const name = employee.name || employee.phone;
          const role = roles.find(item => item.id === employee.team_role_id);
          const canManage = employee.can_manage ?? isOwner;
          const busy = savingPermissionFor !== null;
          return <View key={employee.id} style={ui.list}>
            <AccountRow title={name} icon="account" expanded={expanded === employee.id}
              detail={[employee.name ? employee.phone : '', role?.name ?? (employee.uses_legacy_access ? 'Existing access' : ''), employee.is_active === false ? 'Suspended' : ''].filter(Boolean).join(' · ')}
              onPress={() => setExpanded(expanded === employee.id ? null : employee.id)} />
            {canAssign && canManage && <View style={styles.employeeDetails}>
              {roleEditor?.employeeId === employee.id ? <>
                {customRoles.length ? <>
                  <RoleChoices roles={customRoles} selected={roleEditor.roleId} disabled={busy}
                    onSelect={choice => setRoleEditor({ employeeId: employee.id, roleId: choice.id })} />
                  <AccountAction kind="primary" label={savingPermissionFor === employee.id ? 'Saving…' : 'Save role'}
                    disabled={busy || !roleEditor.roleId || roleEditor.roleId === employee.team_role_id}
                    onPress={() => {
                      const choice = customRoles.find(candidate => candidate.id === roleEditor.roleId);
                      if (choice) void assignRole(businessId, employee, choice);
                    }} />
                </> : isOwner ? <AccountAction label="Create a role" onPress={() => router.push('/role-permissions')} />
                  : <Text style={ui.muted}>No roles available to assign.</Text>}
                <AccountAction label="Cancel" disabled={busy} onPress={() => setRoleEditor(null)} />
              </> : <AccountAction label="Change role" disabled={busy}
                onPress={() => setRoleEditor({ employeeId: employee.id, roleId: employee.team_role_id ?? null })} />}
            </View>}
            {expanded === employee.id && <View style={styles.employeeDetails}>
              <Text style={ui.label}>Assigned shop</Text>
              {canAssign && canManage ? <View style={ui.section}>
                <AccountAction label="No shop restriction" selected={!employee.assigned_shop_id} disabled={busy}
                  onPress={() => void assignShop(employee, null)} />
                {shops.map(shop => <AccountAction key={shop.id} label={shop.name} selected={shop.id === employee.assigned_shop_id}
                  disabled={busy} onPress={() => void assignShop(employee, shop.id)} />)}
              </View> : <Text style={ui.muted}>{shops.find(shop => shop.id === employee.assigned_shop_id)?.name
                ?? (employee.assigned_shop_id ? 'Assigned shop unavailable' : 'No shop restriction')}</Text>}
              {employee.is_active !== undefined && <AccessSwitch label="Business access" detail={employee.is_active ? 'Active' : 'Suspended'}
                value={employee.is_active} disabled={busy || !canSuspend || !canManage} onChange={value => void setEmployeeStatus(employee, value)} />}
              {canChangePhone && employee.is_active && canManage && phoneRequestFor !== employee.id && <AccountAction label="Change login phone" disabled={sendingVerification}
                onPress={() => startVerification(employee.id)} />}
              {phoneRequestFor === employee.id && <>
                <AccountError message={error} />
                {verificationForm}
              </>}
              {verifiedEmployee === employee.id && verificationNotice}
              {isOwner && employee.uses_legacy_access !== false && <View style={ui.section}>
                <Text style={ui.label}>Existing access</Text>
                <AccessSwitch label="Manage shops and warehouses" value={employee.can_manage_locations} disabled={busy}
                  onChange={value => void setLocationPermission(employee, value)} />
                <AccessSwitch label="Post stock changes" value={employee.can_post_stock} disabled={busy}
                  onChange={value => void setStockPermission(employee, value)} />
                <AccessSwitch label="Manage purchases" value={employee.can_manage_purchases} disabled={busy}
                  onChange={value => void setPurchasePermission(employee, value)} />
              </View>}
            </View>}
          </View>;
        })}
    </View>
    {canInvite && pendingInvitations.length > 0 && <View style={ui.section}>
      <Text accessibilityRole="header" style={ui.sectionTitle}>Pending invitations</Text>
      {pendingInvitations.map(invitation => <View key={invitation.id} style={ui.card}>
        <Text style={ui.label}>{invitation.phone}</Text>
        <Text style={ui.muted}>{invitation.role}</Text>
      </View>)}
    </View>}
  </AccountPage>;
}

function RoleChoices({ roles, selected, disabled, onSelect }: {
  roles: TeamRole[]; selected?: number | null; disabled: boolean; onSelect: (role: TeamRole) => void;
}) {
  return <View style={ui.section}>
    <Text style={ui.label}>{selected ? 'Role · ' + (roles.find(role => role.id === selected)?.name ?? 'Existing access') : 'Choose a role'}</Text>
    <View style={ui.wrap}>
      {roles.map(role => <AccountAction key={role.id} label={role.name} kind={selected === role.id ? 'primary' : 'secondary'}
        disabled={disabled} selected={selected === role.id} onPress={() => onSelect(role)} />)}
    </View>
  </View>;
}

function AccessSwitch({ label, detail, value, disabled, onChange }: {
  label: string; detail?: string; value: boolean; disabled: boolean; onChange: (value: boolean) => void;
}) {
  return <View style={styles.access}>
    <View style={ui.flex}>
      <Text style={ui.label}>{label}</Text>
      {!!detail && <Text style={ui.muted}>{detail}</Text>}
    </View>
    <Switch accessibilityLabel={label} value={value} disabled={disabled} onValueChange={onChange}
      trackColor={{ true: palette.primary, false: palette.border }} thumbColor={value ? palette.primaryDeep : palette.surface} />
  </View>;
}

const styles = StyleSheet.create({
  notice: { backgroundColor: palette.primarySoft, borderRadius: radius.md },
  employeeDetails: { padding: spacing.lg, gap: spacing.md, borderTopWidth: 1, borderTopColor: palette.border },
  access: { minHeight: 48, flexDirection: 'row', alignItems: 'center', gap: spacing.md },
});
