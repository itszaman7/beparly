import { useEffect, useState } from 'react';
import { router } from 'expo-router';
import { Modal, Pressable, ScrollView, StyleSheet, TextInput, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppSymbol } from '@/components/app-symbol';
import { AppText as Text } from '@/components/app-text';
import { TABLET_WIDTH } from '@/constants/responsive';
import { PressScale } from '@/components/motion';
import { elevation, palette, radius, spacing } from '@/constants/design-system';
import { useAuth } from '@/features/auth/auth-context';
import { api, type BusinessSwitcherStat, type StockLocation } from '@/services/api';

export function BusinessPicker({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const { width } = useWindowDimensions();
  const wide = width >= TABLET_WIDTH;
  const { session, selectBusiness, preferredShopId, selectShop } = useAuth();
  const [stats, setStats] = useState<BusinessSwitcherStat[] | null>(null);
  const [statsError, setStatsError] = useState(false);
  const [shopPickerBusinessId, setShopPickerBusinessId] = useState<number | null>(null);
  const token = session?.token;
  const currentBusinessId = session?.account?.business.id;
  const [shopList, setShopList] = useState<{
    businessId: number; shops: StockLocation[]; assignedShopId?: number | null; error?: boolean;
  } | null>(null);

  useEffect(() => {
    if (!visible || !token) return;
    let active = true;
    void api.businessSwitcherSummary(token)
      .then((result) => { if (active) { setStats(result.businesses); setStatsError(false); } })
      .catch(() => { if (active) { setStats(null); setStatsError(true); } });
    return () => { active = false; };
  }, [visible, token]);

  useEffect(() => {
    if (!visible || !token || !currentBusinessId) return;
    let active = true;
    void api.locations(token, currentBusinessId)
      .then(result => {
        if (active) setShopList({
          businessId: currentBusinessId,
          shops: result.locations.filter(location => location.type === 'shop' && location.is_active),
          assignedShopId: result.assigned_shop_id,
        });
      })
      .catch(() => { if (active) setShopList({ businessId: currentBusinessId, shops: [], error: true }); });
    return () => { active = false; };
  }, [visible, token, currentBusinessId]);
  if (!session) return null;

  const currentStats = stats?.length === session.businesses.length ? stats : null;
  const statByBusiness = new Map(currentStats?.map((item) => [item.business_id, item]));
  const products = currentStats?.reduce((total, item) => total + item.products, 0);
  const locations = currentStats?.reduce((total, item) => total + item.locations, 0);
  const currentShops = shopList?.businessId === currentBusinessId ? shopList : null;
  const assignedShopId = currentShops?.assignedShopId === undefined
    ? session.account?.assigned_shop_id : currentShops.assignedShopId;
  const shops = currentShops?.shops ?? [];
  const currentShopId = assignedShopId ?? (shops.find(shop => shop.id === preferredShopId)
    ?? shops.find(shop => shop.is_default) ?? shops[0])?.id;
  const currentShop = shops.find(shop => shop.id === currentShopId);
  const choosingShop = !!currentBusinessId && currentBusinessId === shopPickerBusinessId && !assignedShopId;

  function closePicker() {
    setShopPickerBusinessId(null);
    onClose();
  }

  function openBusiness(businessId: number) {
    closePicker();
    if (businessId === currentBusinessId) {
      router.navigate({ pathname: '/business-settings', params: { businessId: String(businessId) } });
    } else {
      selectBusiness(businessId);
    }
  }

  return (
    <Modal visible={visible} transparent animationType="slide"
      onRequestClose={choosingShop ? () => setShopPickerBusinessId(null) : closePicker}>
      <View style={[styles.modal, wide && styles.centeredModal]}>
        <Pressable style={styles.backdrop} onPress={closePicker} accessibilityLabel="Close picker" />
        <SafeAreaView edges={wide ? [] : ['bottom']} style={[styles.sheet, wide && styles.centeredSheet]}>
          <View style={styles.handle} />
          <View style={styles.sheetHeading}>
            <View style={styles.headingCopy}>
              {choosingShop ? <Pressable onPress={() => setShopPickerBusinessId(null)} accessibilityRole="button"
                accessibilityLabel="Back to businesses" style={styles.back}>
                <AppSymbol name="back" color={palette.primaryDeep} size={20} />
              </Pressable> : null}
              <View style={styles.businessCopy}>
                <Text style={styles.title} accessibilityRole="header">{choosingShop ? 'Select shop' : 'Your businesses'}</Text>
                <Text style={styles.subtitle}>{choosingShop ? session.account?.business.name : 'Choose where you want to work.'}</Text>
              </View>
            </View>
            <Pressable onPress={closePicker} accessibilityRole="button" style={styles.close}><Text style={styles.closeText}>Close</Text></Pressable>
          </View>
          {choosingShop ? <ShopSearch shops={shops} currentShopId={currentShopId} onSelect={(shopId) => {
            selectShop(shopId);
            closePicker();
          }} /> : <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.sheetContent}>
            <View style={styles.summary}>
              <Text style={styles.summaryTitle}>Across your businesses</Text>
              <View style={styles.summaryGrid}>
                <View style={styles.summaryMetric}><Text style={styles.summaryValue}>{session.businesses.length}</Text><Text style={styles.summaryLabel}>Businesses</Text></View>
                <View style={styles.summaryMetric}><Text style={styles.summaryValue}>{currentStats ? products : '—'}</Text><Text style={styles.summaryLabel}>Products</Text></View>
                <View style={styles.summaryMetric}><Text style={styles.summaryValue}>{currentStats ? locations : '—'}</Text><Text style={styles.summaryLabel}>Locations</Text></View>
              </View>
              {statsError && <Text style={styles.summaryHint}>Business counts are unavailable right now.</Text>}
            </View>
            {session.businesses.map((business) => (
              <PressScale
                key={business.id}
                onPress={() => openBusiness(business.id)}
                accessibilityRole="button"
                accessibilityLabel={business.id === currentBusinessId ? `Open ${business.name} settings` : `Switch to ${business.name}`}>
                <View style={[styles.businessRow, business.id === currentBusinessId && styles.selectedRow]}>
                  <View style={styles.businessAvatar}><Text style={styles.businessInitial}>{business.name.charAt(0).toUpperCase()}</Text></View>
                  <View style={styles.businessCopy}>
                    <Text style={styles.businessName} numberOfLines={1}>{business.name}</Text>
                    <Text style={styles.businessRole}>{business.role === 'owner' ? 'Owner' : 'Employee'}{business.id === currentBusinessId ? ' · Current' : ''}</Text>
                    {statByBusiness.has(business.id) && <Text style={styles.businessStats}>
                      {statByBusiness.get(business.id)?.products} products · {statByBusiness.get(business.id)?.locations} locations
                    </Text>}
                  </View>
                  <AppSymbol name="chevron" color={palette.muted} size={20} />
                </View>
              </PressScale>
            ))}
            {currentBusinessId ? <View style={styles.shopSection}>
              {!currentShop ? <Text style={styles.businessRole}>
                {!currentShops ? 'Loading shops…' : currentShops.error ? 'Shops are unavailable right now.'
                  : assignedShopId ? 'Your assigned shop is unavailable.' : 'No active shops.'}
              </Text> : assignedShopId ? <View style={styles.shopRow}>
                <View style={styles.businessCopy}>
                  <Text style={styles.businessRole}>Assigned shop</Text>
                  <Text style={styles.businessName} numberOfLines={1}>{currentShop.name}</Text>
                </View>
              </View> : <Pressable accessibilityRole="button" accessibilityLabel={`Change shop, current shop ${currentShop.name}`}
                onPress={() => setShopPickerBusinessId(currentBusinessId)} style={styles.shopRow}>
                <View style={styles.businessCopy}>
                  <Text style={styles.businessRole}>Current shop</Text>
                  <Text style={styles.businessName} numberOfLines={1}>{currentShop.name}</Text>
                </View>
                <AppSymbol name="chevron" color={palette.muted} size={20} />
              </Pressable>}
            </View> : null}
            {session.businesses.some((business) => business.role === 'owner') && <PressScale
              onPress={() => { closePicker(); router.push('/businesses/new'); }}
              accessibilityRole="button" accessibilityLabel="Create a new shop">
              <View style={styles.addRow}>
                <View style={styles.addAvatar}><AppSymbol name="plus" color={palette.primaryDeep} size={20} /></View>
                <Text style={styles.businessName}>Create a new shop</Text>
              </View>
            </PressScale>}
          </ScrollView>}
        </SafeAreaView>
      </View>
    </Modal>
  );
}

function ShopSearch({ shops, currentShopId, onSelect }: {
  shops: StockLocation[];
  currentShopId?: number | null;
  onSelect: (shopId: number) => void;
}) {
  const [search, setSearch] = useState('');
  const query = search.trim().toLowerCase();
  const results = shops.filter(shop => shop.name.toLowerCase().includes(query));

  return <>
    <View style={styles.search}>
      <AppSymbol name="search" color={palette.muted} size={18} />
      <TextInput value={search} onChangeText={setSearch} accessibilityLabel="Search shops"
        placeholder="Search by shop name" placeholderTextColor={palette.muted}
        autoCorrect={false} returnKeyType="search" style={styles.searchInput} />
    </View>
    <ScrollView keyboardDismissMode="on-drag" keyboardShouldPersistTaps="handled" contentContainerStyle={styles.sheetContent}>
      {results.length ? results.map(shop => (
        <Pressable key={shop.id} accessibilityRole="button" accessibilityState={{ selected: shop.id === currentShopId }}
          onPress={() => onSelect(shop.id)} style={[styles.shopRow, shop.id === currentShopId && styles.selectedRow]}>
          <Text style={[styles.businessName, styles.shopName]}>{shop.name}</Text>
          {shop.id === currentShopId ? <AppSymbol name="activate" color={palette.primaryDeep} size={20} /> : null}
        </Pressable>
      )) : <Text accessibilityLiveRegion="polite" style={styles.businessRole}>
        {query ? 'No shops match your search.' : 'No active shops.'}
      </Text>}
    </ScrollView>
  </>;
}

const styles = StyleSheet.create({
  modal: { flex: 1, justifyContent: 'flex-end' },
  centeredModal: { justifyContent: 'center', alignItems: 'center', padding: spacing.lg },
  backdrop: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: 'rgba(11, 35, 31, 0.45)' },
  sheet: { backgroundColor: palette.background, borderTopLeftRadius: radius.xl, borderTopRightRadius: radius.xl, maxHeight: '85%', ...elevation.hero },
  centeredSheet: { width: '100%', maxWidth: 560, borderBottomLeftRadius: radius.xl, borderBottomRightRadius: radius.xl },
  handle: { width: 38, height: 4, borderRadius: 2, backgroundColor: palette.border, alignSelf: 'center', marginTop: spacing.sm },
  sheetHeading: { padding: spacing.xl, paddingBottom: spacing.md, flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: spacing.md },
  headingCopy: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center', borderRadius: radius.sm, backgroundColor: palette.primarySoft },
  title: { color: palette.ink, fontSize: 21, fontWeight: '700' },
  subtitle: { color: palette.muted, fontSize: 13, marginTop: spacing.xs },
  close: { minHeight: 40, justifyContent: 'center', paddingHorizontal: spacing.sm },
  closeText: { color: palette.primaryDeep, fontSize: 13, fontWeight: '600' },
  sheetContent: { paddingHorizontal: spacing.xl, paddingBottom: spacing.xxl, gap: spacing.sm },
  summary: { backgroundColor: palette.primaryDeep, borderRadius: radius.lg, padding: spacing.lg, marginBottom: spacing.sm, gap: spacing.md },
  summaryTitle: { color: '#FFFFFF', fontSize: 14, fontWeight: '700' },
  summaryGrid: { flexDirection: 'row', gap: spacing.sm },
  summaryMetric: { flex: 1, backgroundColor: 'rgba(255,255,255,0.12)', borderRadius: radius.sm, padding: spacing.sm, minHeight: 65, justifyContent: 'center' },
  summaryValue: { color: '#FFFFFF', fontSize: 22, fontWeight: '700' },
  summaryLabel: { color: '#D7F5F0', fontSize: 11 },
  summaryHint: { color: '#D7F5F0', fontSize: 12 },
  businessRow: { backgroundColor: palette.surface, borderWidth: 1, borderColor: palette.border, borderRadius: radius.md, padding: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 68 },
  addRow: { backgroundColor: palette.surface, borderWidth: 1, borderColor: palette.border, borderRadius: radius.md, padding: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 68, marginTop: spacing.sm },
  addAvatar: { width: 42, height: 42, borderRadius: radius.sm, backgroundColor: palette.primarySoft, alignItems: 'center', justifyContent: 'center' },
  selectedRow: { borderColor: palette.primary, backgroundColor: '#F5FCFA' },
  businessAvatar: { width: 42, height: 42, borderRadius: radius.sm, backgroundColor: palette.primarySoft, alignItems: 'center', justifyContent: 'center' },
  businessInitial: { color: palette.primaryDeep, fontSize: 18, fontWeight: '700' },
  businessCopy: { flex: 1, gap: spacing.xs },
  businessName: { color: palette.ink, fontSize: 15, fontWeight: '700' },
  businessRole: { color: palette.muted, fontSize: 12 },
  businessStats: { color: palette.secondary, fontSize: 11 },
  shopSection: { marginTop: spacing.sm },
  shopRow: { backgroundColor: palette.surface, borderWidth: 1, borderColor: palette.border, borderRadius: radius.md, padding: spacing.md, flexDirection: 'row', alignItems: 'center', gap: spacing.sm, minHeight: 48 },
  shopName: { flex: 1 },
  search: { marginHorizontal: spacing.xl, marginBottom: spacing.md, paddingHorizontal: spacing.md, gap: spacing.sm, flexDirection: 'row', alignItems: 'center', backgroundColor: palette.surface, borderWidth: 1, borderColor: palette.border, borderRadius: radius.md },
  searchInput: { flex: 1, minHeight: 46, paddingVertical: spacing.sm, color: palette.ink, fontSize: 15 },
});
