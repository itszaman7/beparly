import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, Platform, Pressable, StyleSheet, Switch, View } from 'react-native';

import { AppSymbol } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { palette, radius, spacing } from '@/constants/design-system';
import { AccountAction, AccountError, AccountField, AccountPage, AccountRow, accountStyles as ui } from '@/features/auth/account-ui';
import { useAuth } from '@/features/auth/auth-context';
import { permissionCopy, permissionGroups, starterRoles } from '@/features/auth/team-permissions';
import { api, type TeamRole } from '@/services/api';

export default function RolePermissionsScreen() {
  const { session } = useAuth();
  const account = session?.account;
  if (!session || account?.role !== 'owner') {
    return <AccountPage title="Role permissions" back="/explore">
      <Text style={ui.muted}>Only the business owner can manage roles.</Text>
    </AccountPage>;
  }
  return <Roles key={account.business.id} token={session.token} businessId={account.business.id} businessName={account.business.name} />;
}

function Roles({ token, businessId, businessName }: { token: string; businessId: number; businessName: string }) {
  const [roles, setRoles] = useState<TeamRole[]>([]);
  const [catalog, setCatalog] = useState<string[]>([]);
  const [assignedRoleIds, setAssignedRoleIds] = useState<number[]>([]);
  const [editing, setEditing] = useState<TeamRole | 'new' | null>(null);
  const [name, setName] = useState('');
  const [permissions, setPermissions] = useState<string[]>([]);
  const [openGroup, setOpenGroup] = useState<string | null>(null);
  const [showTemplates, setShowTemplates] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [roleData, employeeData] = await Promise.all([api.teamRoles(token, businessId), api.employees(token, businessId)]);
      setRoles(roleData.roles);
      setCatalog(roleData.permissions);
      setAssignedRoleIds(employeeData.employees.flatMap(employee => employee.team_role_id == null ? [] : [employee.team_role_id]));
      setLoaded(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load roles.');
    } finally {
      setLoading(false);
    }
  }, [token, businessId]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));

  function openEditor(role: TeamRole | 'new') {
    setEditing(role);
    setName(role === 'new' ? '' : role.name);
    setPermissions(role === 'new' ? [] : role.permissions);
    setOpenGroup(null);
    setShowTemplates(false);
    setError('');
    setNotice('');
  }

  async function save() {
    if (!editing || !name.trim() || saving) return;
    setSaving(true);
    setError('');
    try {
      const { role } = await api.saveTeamRole(token, businessId, { name: name.trim(), permissions }, editing === 'new' ? undefined : editing);
      setRoles(current => [...current.filter(item => item.id !== role.id), role]);
      setEditing(null);
      setNotice('Role saved. Assign it from Employees.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the role.');
    } finally {
      setSaving(false);
    }
  }

  async function deleteRole(role: TeamRole) {
    setSaving(true);
    setError('');
    try {
      await api.deleteTeamRole(token, businessId, role.id);
      setRoles(current => current.filter(item => item.id !== role.id));
      setEditing(null);
      setNotice('Role deleted.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not delete the role.');
    } finally {
      setSaving(false);
    }
  }

  function confirmDelete(role: TeamRole) {
    const message = 'Delete ' + role.name + '?';
    if (Platform.OS === 'web') {
      if (window.confirm(message)) void deleteRole(role);
    } else {
      Alert.alert(message, 'This role will be removed from the business.', [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Delete role', style: 'destructive', onPress: () => void deleteRole(role) },
      ]);
    }
  }

  const customRoles = roles.filter(role => !role.preserves_legacy_access);
  const assigned = editing && editing !== 'new' ? assignedRoleIds.filter(id => id === editing.id).length : 0;

  if (!editing) return <AccountPage title="Role permissions" subtitle={businessName} back="/explore" onRefresh={load}>
    <AccountError message={error} />
    {!!notice && <Text accessibilityLiveRegion="polite" style={styles.notice}>{notice}</Text>}
    {loading && !loaded ? <ActivityIndicator color={palette.primaryDeep} /> : loaded ? <>
      <AccountAction kind="primary" label="Create role" onPress={() => openEditor('new')} />
      <AccountAction label="Change employee roles" onPress={() => router.push('/team')} />
      {customRoles.length ? <View style={ui.list}>
        {customRoles.map((role, index) => <View key={role.id}>
          {index > 0 && <View style={ui.divider} />}
          <AccountRow title={role.name} detail={role.permissions.length + ' permissions'} icon="listSelect" onPress={() => openEditor(role)} />
        </View>)}
      </View> : <View style={ui.card}>
        <Text style={ui.label}>No custom roles yet</Text>
        <Text style={ui.muted}>Create a role to choose what employees can do, then assign it from Employees.</Text>
      </View>}
    </> : <AccountAction label="Try again" onPress={() => void load()} />}
  </AccountPage>;

  return <AccountPage key={editing === 'new' ? 'new' : editing.id} title={editing === 'new' ? 'Create role' : 'Edit role'}
    subtitle={editing === 'new' ? businessName : assigned + (assigned === 1 ? ' employee assigned' : ' employees assigned')}
    footer={<>
      <AccountError message={error} />
      <View style={styles.footerActions}>
        <AccountAction label="Cancel" disabled={saving} onPress={() => { setEditing(null); setError(''); }} />
        <View style={styles.grow}><AccountAction kind="primary" label={saving ? 'Saving…' : 'Save role'} disabled={saving || !name.trim()} onPress={() => void save()} /></View>
      </View>
    </>}>
    <View style={ui.card}>
      <AccountField label="Role name" value={name} onChangeText={setName} placeholder="e.g. Cashier" maxLength={100} editable={!saving} />
      {editing === 'new' && <>
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: showTemplates }} style={styles.group}
          onPress={() => setShowTemplates(value => !value)}>
          <Text style={styles.link}>Use a starter role</Text>
          <AppSymbol name={showTemplates ? 'up' : 'down'} size={20} color={palette.primaryDeep} />
        </Pressable>
        {showTemplates && <View style={ui.wrap}>
          {starterRoles.map(([title, grants]) => <AccountAction key={title} label={title} disabled={saving} onPress={() => {
            setName(title);
            setPermissions(grants.filter(grant => catalog.includes(grant)));
            setShowTemplates(false);
          }} />)}
        </View>}
      </>}
    </View>
    <View style={ui.section}>
      <Text style={ui.sectionTitle}>Permissions</Text>
      <Text style={ui.muted}>Open a section and turn on the tasks staff with this role should be allowed to do.</Text>
      {Object.entries(permissionGroups).map(([group, title]) => {
        const grants = catalog.filter(grant => grant.startsWith(group + '.') && permissionCopy[grant]);
        if (!grants.length) return null;
        const expanded = openGroup === group;
        const enabledCount = grants.filter(grant => permissions.includes(grant)).length;
        return <View key={group} style={ui.list}>
          <Pressable accessibilityRole="button" accessibilityState={{ expanded }}
            onPress={() => setOpenGroup(expanded ? null : group)} style={[styles.group, styles.groupHeader, expanded && styles.open]}>
            <Text style={[ui.label, styles.grow]}>{title}</Text>
            <Text style={enabledCount ? styles.link : ui.muted}>{enabledCount} of {grants.length}</Text>
            <AppSymbol name={expanded ? 'up' : 'down'} size={20} color={palette.primaryDeep} />
          </Pressable>
          {expanded && grants.map(grant => {
            const enabled = permissions.includes(grant);
            const { label, description } = permissionCopy[grant];
            return <View key={grant} style={styles.permission}>
              <View style={styles.permissionCopy}>
                <Text style={ui.label}>{label}</Text>
                <Text style={ui.muted}>{description}</Text>
              </View>
              <Switch accessibilityLabel={label} accessibilityHint={description} value={enabled} disabled={saving}
                trackColor={{ true: palette.primary, false: palette.border }} thumbColor={enabled ? palette.primaryDeep : palette.surface}
                onValueChange={value => setPermissions(current => value
                  ? [...current.filter(item => item !== grant && (!grant.startsWith('sales.view_') || !item.startsWith('sales.view_'))), grant]
                  : current.filter(item => item !== grant))} />
            </View>;
          })}
        </View>;
      })}
    </View>
    {editing !== 'new' && assigned === 0 && <AccountAction kind="danger" label="Delete unused role" disabled={saving}
      onPress={() => confirmDelete(editing)} />}
  </AccountPage>;
}

const styles = StyleSheet.create({
  group: { minHeight: 46, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.sm },
  groupHeader: { minHeight: 54, paddingHorizontal: spacing.lg },
  open: { backgroundColor: palette.primarySoft },
  permission: { minHeight: 54, flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingVertical: spacing.sm,
    paddingHorizontal: spacing.lg, borderTopWidth: 1, borderTopColor: palette.border },
  permissionCopy: { flex: 1, gap: spacing.xs },
  link: { color: palette.primaryDeep, fontSize: 13, fontWeight: '700' },
  grow: { flex: 1 },
  footerActions: { flexDirection: 'row', gap: spacing.sm },
  notice: { color: palette.primaryDeep, backgroundColor: palette.primarySoft, borderRadius: radius.sm, padding: spacing.md },
});
