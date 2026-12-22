import { Platform } from 'react-native';
import { File as ExpoFile, UploadType } from 'expo-file-system';
import type { ReportDocument, ReportFormat } from '@/features/reports/document-types';
import type { CheckoutPayload } from '@/features/sales/checkout-command';

export type Account = {
  user: { id: number; name: string; phone: string; avatar_url: string | null };
  business: { id: number; name: string; phone?: string; address?: string; logo_url?: string | null; show_currency_symbol?: boolean; invoice_footer_text?: string; label_print_settings?: LabelPrintSettings; invoice_paper?: 'A4' | 'A5'; receipt_paper?: '58mm' | '80mm'; timezone?: string };
  role: 'owner' | 'employee';
  permissions?: string[];
  uses_legacy_access?: boolean;
  permission_revision?: string;
  assigned_shop_id?: number | null;
  can_manage_purchases?: boolean;
};

export type LabelPrintSettings = { paper: '4x6' | '4x6_metric' | '2x4' | 'custom'; width_mm: number; height_mm: number;
  horizontal_offset_mm: number; vertical_offset_mm: number; scale_percent: number; inner_padding_mm: number;
  rotation: 0 | 90 | 180 | 270; safe_margin_mm: number };

export type BusinessProfile = Account['business'] & { role: Account['role']; can_manage_purchases?: boolean; permissions?: string[]; permission_revision?: string; uses_legacy_access?: boolean; assigned_shop_id?: number | null };
export type BusinessSwitcherStat = { business_id: number; products: number; locations: number };
export type AuthResult = { token: string; user: Account['user']; businesses: BusinessProfile[]; authorization_expires_at?: string };
export type PasswordChangeTicket = {
  id: number; status: 'pending' | 'approved' | 'used' | 'rejected' | 'expired'; created_at: string; expires_at: string | null;
};
export type Employee = { id: number; name: string; phone: string; can_manage_locations: boolean; can_post_stock: boolean; can_manage_purchases: boolean; is_active?: boolean; team_role_id?: number | null; can_manage?: boolean; uses_legacy_access?: boolean; assigned_shop_id?: number | null };
export type TeamRole = { id: number; name: string; permissions: string[]; revision: number; preserves_legacy_access?: boolean };
export type Supplier = { id: string; name: string; phone: string; address: string; area: string; district: string; notes: string; payment_terms: string; image_url: string | null; to_pay: string; supplier_advance: string; supplier_ledger_id?: string | null; opening_payables?: { id: string; amount: string; paid: string; due: string }[] };
export type PurchaseLineInput = { product_id: string; variant_id?: string; unit_id?: string; batch_id?: string; quantity: string; unit_cost: string };
export type AddedRecordNote = { text: string; actor: string; created_at: string };
export type PurchaseCatalogItem = { product_id: string; variant_id: string; name: string; variant_label: string; sku: string; barcode: string; package_barcode_match?: boolean; base_unit: string; tracking_mode: Product['tracking_mode']; image_url: string | null; stock: string; last_purchase_cost: string | null; default_purchase_cost: string | null };
export type PurchaseInput = { supplier_id: string; location_id: number; notes?: string; lines: PurchaseLineInput[] };
export type PurchaseRecord = { added_notes?: AddedRecordNote[]; id: string; number: string; status: 'draft' | 'completed' | 'cancelled'; supplier_id: string; supplier_name: string; location_id: number; location_name: string; total: string; paid: string; due: string; due_date?: string | null; notes: string; created_at: string; completed_at: string | null; cancellation_reason: string; lines?: (PurchaseLineInput & { id: number; product_name: string; variant_name: string; sku: string; image_url: string | null; base_unit: string; tracking_mode: Product['tracking_mode']; unit_name: string; lot_code: string; base_quantity: string; line_total: string })[]; operations?: { id: string; kind: string; amount: string; created_at: string }[] };
export type RecordAttachment = { id: string; name: string; content_type: string; size: number; created_at: string };
export type MediaImage = { id: string; name: string; size: number; created_at: string; image_url: string;
  used_by?: { products: { id: string; name: string }[]; suppliers: { id: string; name: string }[]; business_logo: boolean } };
export type PendingAttachment = { commandId: string; uri: string; name: string; contentType: string; size?: number; file?: File };
export type AttachmentKind = 'expense' | 'purchase';
export type SupplierAction = { kind: 'payment' | 'payment_refund' | 'advance' | 'advance_refund' | 'apply_advance' | 'allocation_reversal'; amount: string; account_id?: string; purchase_id?: string; opening_id?: string };
export type StockLocation = {
  id: number;
  business_id: number;
  name: string;
  type: 'shop' | 'warehouse';
  address: string;
  is_default: boolean;
  is_active: boolean;
};
export type LocationInput = { name: string; type: StockLocation['type']; address: string };
export type Category = { id: string; name: string; parent: string | null; is_active: boolean };
export type Product = {
  stock_quantity?: string;
  supplier_id?: string | null;
  supplier?: { id: string; name: string };
  id: string; name: string; product_type: 'simple' | 'variant'; variant_count?: number; description: string; specifications?: Record<string, string>; sku: string; barcode: string;
  category: string | null; base_unit: string; purchase_price: string | null;
  retail_price: string | null; wholesale_price: string | null; image_url: string | null;
  minimum_stock: string; tracking_mode: 'simple' | 'batch' | 'expiry';
  is_active: boolean; created_at: string; updated_at: string;
  variants?: Variant[];
  sellable_stock?: string | null; stock_by_unit?: { unit: string; quantity: string }[] | null; low_stock?: boolean; out_of_stock?: boolean;
};
export type Variant = { id: string; label: string; sku: string; barcode: string; base_unit: string;
  stock_quantity?: string;
  updated_at?: string;
  purchase_price: string | null; retail_price: string | null; wholesale_price: string | null;
  minimum_stock: string; tracking_mode: Product['tracking_mode']; is_active: boolean; sellable_stock?: string; out_of_stock?: boolean;
  selections: Record<string, string> };
export type ProductAttribute = { id: string; name: string; values: { id: string; value: string }[] };
export type BarcodeTarget = { product_id: string; variant_id: string; product_name: string; variant_name: string;
  product_type: 'simple' | 'variant'; sellable_stock: string; sku: string; barcode: string; base_unit: string; unit_id: string | null; unit_name: string; factor: string;
  retail_price: string | null; wholesale_price: string | null };
export type VariantInput = { id: string; sku: string; barcode?: string; base_unit: string;
  purchase_price?: string | null; retail_price?: string | null; wholesale_price?: string | null;
  minimum_stock?: string; tracking_mode?: Product['tracking_mode']; selections: Record<string, string>;
  opening_stock?: { quantity: string; unit_cost: string; location_id?: number; lot_code?: string; expires_on?: string } };
export type ProductListOptions = {
  search?: string; page?: number; category?: string; locationId?: number;
  active?: 'all' | 'true' | 'false';
  stock?: 'all' | 'in_stock' | 'low_stock' | 'out_of_stock';
  tracking?: 'all' | Product['tracking_mode'];
  sort?: 'name' | 'name_desc' | 'newest' | 'price_asc' | 'price_desc' | 'stock_asc' | 'stock_desc';
};
export type ProductSummary = { active_products: number; low_stock: number; out_of_stock: number };
export type ProductInput = Partial<Pick<Product, 'id' | 'product_type' | 'description' | 'specifications' | 'sku' | 'barcode' | 'category' | 'base_unit' | 'purchase_price' | 'retail_price' | 'wholesale_price' | 'minimum_stock' | 'tracking_mode' | 'is_active'>> & { name: string;
  attributes?: { name: string; values: string[] }[]; variants?: VariantInput[];
  opening_stock?: { quantity: string; unit_cost: string; location_id?: number; lot_code?: string; expires_on?: string } };
export type StockSummary = { physical: string; sellable: string; inventory_value: string; expired: string; expiring_soon: string; locations: { id: number; name: string; quantity: string }[]; stock_by_unit?: { unit: string; quantity: string; physical?: string }[] };
export type LocationOverview = {
  summary: { inventory_value: string; sku_count: number; low_stock_count: number; expiring_soon_count: number };
  inventory: { product_id: string; variant_id: string; sku: string; name: string; unit: string;
    available_quantity: string; physical_quantity: string; stock_value: string | null; purchase_cost: string;
    returning_quantity: null; shortage_quantity: null; low_stock: boolean; expiring_soon: boolean }[];
};
export type LocationMovement = { id: string; product_id: string; variant_id: string; variant_label: string; sku: string; unit: string;
  name: string; type: string; quantity_change: string; created_at: string };
export type ProductUnit = { id: string; name: string; factor: string; selling_price: string | null; barcode: string; is_active: boolean };
export type StockBatch = { id: string; lot_code: string; expires_on: string | null; location_id: number | null; location: string; physical: string; sellable: string; status: 'ok' | 'expired' | 'expiring_soon' };
export type ProductMovement = { id: string; type: string; quantity_change: string; location: string; location_id: number; batch: string | null; batch_id: string | null; reason: string; created_at: string };
export type AuditEvent = { id: string; entity_type: string; entity_id: string; subject: string; location_id: number | null; action: string; changes: Record<string, unknown>; actor: string; created_at: string };
export type MoneyAccount = { id: string; name: string; kind: 'cash' | 'bank' | 'wallet' | 'other'; masked_reference: string; is_default: boolean; is_active: boolean; shop_id?: number | null; balance: string; created_at: string };
export type PurchasePaymentAccount = Pick<MoneyAccount, 'id' | 'name' | 'kind' | 'masked_reference' | 'is_default' | 'is_active' | 'balance'>;
export type MoneyTransaction = { custom_reason?: string; id: string; kind: string; amount: string; account_id: string; destination_id: string | null; contact_id: string | null; note: string; reference: string; event_date: string; created_at: string; reversed: boolean };
export type MoneyLedgerEntry = MoneyTransaction & { debit: string; credit: string; change: string; direction: 'in' | 'out' };
export type FinancialAmounts = { income: string; product_cost: string; other_expenses: string; profit_loss: string };
export type FinancialSummary = { document?: ReportDocument; start_date: string; end_date: string; group_by: 'day' | 'month' | 'year'; rows: ({ period: string; has_activity: boolean } & FinancialAmounts)[]; totals: FinancialAmounts; profit_metrics?: { net_sales: string; other_income: string; gross_profit: string }; breakdown: { income: { id: string; name: string; type: string; amount: string }[]; expenses: { id: string; name: string; type: string; amount: string }[] } };
export type ReportResponse = { start_date?: string; end_date?: string; as_of?: string; total?: string; total_quantity?: string; total_cost?: string; total_outstanding?: string; value?: string; ledger_value?: string | null; expired_awaiting_disposal?: string; expired_awaiting_disposal_cost?: string; recognized_write_off_quantity?: string; recognized_write_off_cost?: string; available?: boolean; reason?: string; reconciled?: boolean | null; next_page?: number | null; page?: number; rows?: Record<string, unknown>[]; buckets?: Record<string, string>; advances?: string; groups?: Record<string, { id: string; name: string; amount: string }[]>; assets?: string; liabilities?: string; equity?: string; current_earnings?: string; total_debit?: string; total_credit?: string; opening_balance?: string; closing_balance?: string; account?: { id: string; display_code?: string; name: string; type: string }; totals?: FinancialAmounts; profit_metrics?: FinancialSummary['profit_metrics'] };
export type ReportSalePreview = { service_title?: string; sale_id: string; sale_number: string; customer_id: string | null; customer_name: string; products: { name: string; variant: string; quantity: string; unit: string }[]; product_count: number; sale_total: string; sale_status: string; posted_date?: string; invoice_date?: string };
export type ReportSalesResponse = { document?: ReportDocument; start_date: string | null; end_date: string | null; as_of: string | null; rows: ReportSalePreview[]; page: number; next_page: number | null };
export type ReportAccount = { code: string; display_code?: string; name: string; type: string };
export type SalesHubSummary = { completed_sales: number; collected_against_sales: string; customer_due: string;
  last_seven_days: { date: string; amount: string; count: number }[] };
export type DashboardActivityRecord = { id: string; kind: 'sale' | 'purchase'; number: string; party_name: string;
  amount: string; created_at: string };
export type Contact = { id: string; name: string; phone: string; customer_type?: 'regular' | 'wholesale'; address?: string; district?: string; area?: string; notes?: string; is_customer: boolean; is_supplier: boolean; customer_ledger_id?: string | null; supplier_ledger_id?: string | null; customer_advance: string; supplier_advance: string; to_collect: string; to_pay: string };
export type SaleReturnReceiptRecord = { id: string; quantity: string; condition: 'sellable' | 'damaged' | 'inspection'; status: 'inspection' | 'restocked' | 'written_off' | 'returned_to_supplier'; disposition_id: string | null; supplier_id: string | null; location_id: number; evidence_reference: string; created_at: string };
export type SaleRecord = { service_title?: string; service_charges?: { id: number; description: string; amount: string }[]; added_notes?: AddedRecordNote[]; id: string; invoice_number: string; challan_number: string; initial_advance: string; quotation_id?: string | null; customer_id: string | null; customer_name: string; customer_phone?: string; customer_address?: Record<string, string>; location_id: number; mode: 'quick' | 'manual'; price_tier: 'retail' | 'wholesale'; status: string; payment_status: string; due_date?: string | null; cancellation_reason?: string; subtotal: string; discount: string; delivery_fee?: string; total: string; net_total?: string; returned_amount?: string; refund_outstanding?: string; paid: string; due: string; purchase_cost?: string; profit?: string; item_count?: number; item_quantity?: string; created_at: string; invoice_date?: string; billing_address?: Record<string, string>; delivery_address?: Record<string, string>; source?: string; notes?: string; payment_account_names?: string[]; lines?: { id: number; product_id: string; variant_id: string; batch_id?: string | null; name: string; variant: string; sku: string; unit: string; quantity: string; returned_quantity?: string; unit_price: string; inventory_cost?: string; image_url?: string; line_total: string }[]; payments?: { id: string; amount: string; account_id: string; account_name?: string; kind: string; created_at: string }[]; returns?: { id: string; reason: string; amount: string; due_reduction: string; delivery_credit: string; refund_amount: string; refund_outstanding: string; refund_account_name: string | null; created_at: string; lines: { id: number; line_id: number; quantity: string; received_quantity: string; condition: 'pending' | 'sellable' | 'damaged'; receipts: SaleReturnReceiptRecord[] }[] }[] };
export type QuotationLineInput = { product_id: string; variant_id?: string; unit_id?: string | null; quantity: string; unit_price?: string };
export type QuotationInput = { version?: number; customer_id?: string | null; customer_name?: string; customer_phone?: string; customer_address?: string; location_id: number; price_tier: 'retail' | 'wholesale'; valid_until?: string | null; delivery_address?: string; notes?: string; discount: string; delivery_fee: string; lines: QuotationLineInput[] };
export type QuotationRecord = { id: string; number: string; status: 'draft' | 'pending' | 'accepted' | 'rejected' | 'cancelled' | 'expired'; version: number; sale_id: string | null; customer_id: string | null; customer_name: string; customer_phone: string; customer_address: string; location_id: number; location_name?: string; price_tier: 'retail' | 'wholesale'; valid_until: string | null; issued_at: string | null; delivery_address: string; notes: string; subtotal: string; discount: string; delivery_fee: string; total: string; created_at: string; updated_at: string; lines?: (QuotationLineInput & { id: number; product_name: string; variant_name: string; image_url?: string; sku: string; unit_name: string; conversion_factor: string; base_quantity: string; line_total: string; unit_price: string })[] };
export type QuotationSaleDraft = { id: string; quotation_id: string; payload: QuotationInput };

export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string, public fields?: Record<string, unknown>) {
    super(message);
  }
}

function apiBaseUrl() {
  const baseUrl = process.env.EXPO_PUBLIC_API_URL?.trim().replace(/\/+$/, '');
  if (!baseUrl) {
    throw new ApiError('API address is missing from this Expo session. Reload GotiBooks.', 0);
  }
  if (!__DEV__ && !baseUrl.startsWith('https://')) {
    throw new ApiError('EXPO_PUBLIC_API_URL must use HTTPS outside development.', 0);
  }
  return baseUrl;
}

export function resolveAssetUrl(value: string | null | undefined) {
  if (!value) return null;
  if (/^(https?:|data:|blob:)/i.test(value)) return value;
  return `${apiBaseUrl()}${value.startsWith('/') ? '' : '/'}${value}`;
}

async function request<T>(path: string, method: 'GET' | 'POST' | 'PATCH' | 'DELETE', data?: object, token?: string, commandId?: string): Promise<T> {
  const baseUrl = apiBaseUrl();
  let response: Response;
  try {
    response = await fetch(`${baseUrl}/api/v1/${path}`, {
      method,
      headers: {
        ...(data ? { 'Content-Type': 'application/json' } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(commandId ? { 'X-Command-ID': commandId } : {}),
      },
      ...(data ? { body: JSON.stringify(data) } : {}),
    });
  } catch {
    throw new ApiError('Could not reach GotiBooks. Check your connection and API address.', 0);
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(result?.error?.message ?? 'Something went wrong. Please try again.', response.status, result?.error?.code, result?.error?.fields);
  }
  if (!result) throw new ApiError('The server returned an unexpected response.', response.status);
  return result as T;
}

async function uploadImage(token: string, businessId: number, productId: string, source: string | File, commandId?: string): Promise<{ product: Product }> {
  return uploadPublicImage(`businesses/${businessId}/products/${productId}/image/`, token, source, 'product.jpg', 'Could not upload image.', commandId) as Promise<{ product: Product }>;
}

async function uploadPublicImage(path: string, token: string, source: string | File, filename: string, fallback: string, commandId?: string): Promise<unknown> {
  const url = `${apiBaseUrl()}/api/v1/${path}`;
  if (Platform.OS !== 'web' && typeof source === 'string' && source.startsWith('file:')) {
    const file = new ExpoFile(source);
    if (!file.exists || !file.size) throw new ApiError('The selected photo is no longer available on this device.', 422);
    let result: { status: number; body: string };
    try {
      result = await file.upload(url, { httpMethod: 'POST', uploadType: UploadType.MULTIPART,
        fieldName: 'image', mimeType: 'image/jpeg', headers: { Authorization: `Bearer ${token}`,
          ...(commandId ? { 'X-Command-ID': commandId } : {}) } });
    } catch (cause) {
      console.warn('Photo upload transport failed', cause);
      throw new ApiError('Photo upload could not reach the server. Check your connection and retry.', 0);
    }
    let data: { error?: { message?: string } } | null = null;
    try { data = JSON.parse(result.body); } catch { /* An upstream proxy may return HTML. */ }
    if (result.status < 200 || result.status >= 300) throw new ApiError(data?.error?.message ?? fallback, result.status);
    if (!data) throw new ApiError('The server returned an unexpected photo response.', result.status);
    return data;
  }
  const data = new FormData();
  if (typeof source !== 'string') {
    data.append('image', source, source.name);
  } else if (Platform.OS === 'web' || source.startsWith('data:')) {
    let blob: Blob;
    try {
      const photo = await fetch(source);
      if (!photo.ok) throw new Error('Photo could not be read.');
      blob = await photo.blob();
    } catch {
      throw new ApiError('The selected photo could not be read. Choose it again.', 422);
    }
    if (!blob.size) throw new ApiError('The selected photo is empty. Choose another image.', 422);
    data.append('image', blob, filename);
  } else {
    data.append('image', { uri: source, name: filename, type: 'image/jpeg' } as unknown as Blob);
  }
  let response: Response;
  try {
    response = await fetch(url, {
      method: 'POST', headers: { Authorization: `Bearer ${token}`,
        ...(commandId ? { 'X-Command-ID': commandId } : {}) }, body: data,
    });
  } catch (cause) {
    console.warn('Photo upload transport failed', cause);
    throw new ApiError('Photo upload could not reach the server. Check your connection and retry.', 0);
  }
  const result = await response.json().catch(() => null);
  if (response.status === 413) throw new ApiError('The photo is too large to upload. Choose a smaller image.', 413);
  if (!response.ok) throw new ApiError(result?.error?.message ?? fallback, response.status);
  if (!result) throw new ApiError('The server returned an unexpected photo response.', response.status);
  return result;
}

async function uploadRecordAttachment(token: string, businessId: number, kind: AttachmentKind, recordId: string, item: PendingAttachment) {
  const data = new FormData();
  if (Platform.OS === 'web') {
    data.append('file', item.file ?? await (await fetch(item.uri)).blob(), item.name);
  } else {
    data.append('file', { uri: item.uri, name: item.name, type: item.contentType } as unknown as Blob);
  }
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}/api/v1/businesses/${businessId}/attachments/${kind}/${recordId}/`, {
      method: 'POST', headers: { Authorization: `Bearer ${token}`, 'X-Command-ID': item.commandId }, body: data,
    });
  } catch { throw new ApiError('Document upload failed. Check your connection and retry.', 0); }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(result?.error?.message ?? 'Could not upload document.', response.status);
  return result as { attachment: RecordAttachment };
}

async function downloadRecordAttachment(token: string, businessId: number, kind: AttachmentKind, recordId: string, attachmentId: string) {
  const response = await fetch(`${apiBaseUrl()}/api/v1/businesses/${businessId}/attachments/${kind}/${recordId}/${attachmentId}/`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new ApiError(result?.error?.message ?? 'Could not open document.', response.status);
  }
  return response;
}

async function uploadSupplierImage(token: string, businessId: number, supplierId: string, uri: string): Promise<{ supplier: Supplier }> {
  return uploadPublicImage(`businesses/${businessId}/suppliers/${supplierId}/image/`, token, uri, 'supplier.jpg', 'Could not upload supplier photo.') as Promise<{ supplier: Supplier }>;
}

async function uploadBusinessLogo(token: string, businessId: number, uri: string): Promise<{ logo_url: string | null }> {
  return uploadPublicImage(`businesses/${businessId}/logo/`, token, uri, 'shop-logo.jpg', 'Could not upload the logo.') as Promise<{ logo_url: string | null }>;
}

export const api = {
  importTypes: (token: string, businessId: number) => request<{ types: import('@/features/imports/types').ImportType[]; max_rows: number; max_bytes: number }>(`businesses/${businessId}/imports/types/`, 'GET', undefined, token),
  importSessions: (token: string, businessId: number) => request<{ sessions: import('@/features/imports/types').ImportSummary[] }>(`businesses/${businessId}/imports/`, 'GET', undefined, token),
  importSession: (token: string, businessId: number, id: string, page = 1) => request<import('@/features/imports/types').ImportSession>(`businesses/${businessId}/imports/${id}/?page=${page}`, 'GET', undefined, token),
  processImport: (token: string, businessId: number, id: string, approvedContacts: string[]) => request<import('@/features/imports/types').ImportSession>(`businesses/${businessId}/imports/${id}/process/`, 'POST', { approved_contacts: approvedContacts }, token),
  resolveImport: (token: string, businessId: number, id: string, position: number, field: string, value: string) =>
    request<import('@/features/imports/types').ImportSession>(`businesses/${businessId}/imports/${id}/resolve/`, 'POST', { position, field, value }, token),
  importUrl: (businessId: number, suffix = '') => `${apiBaseUrl()}/api/v1/businesses/${businessId}/imports/${suffix}`,
  media: (token: string, businessId: number, page = 1) =>
    request<{ images: MediaImage[]; next_page: number | null }>(`businesses/${businessId}/media/?page=${page}`, 'GET', undefined, token),
  mediaDetail: (token: string, businessId: number, id: string) =>
    request<{ image: MediaImage }>(`businesses/${businessId}/media/${id}/`, 'GET', undefined, token),
  uploadMedia: (token: string, businessId: number, uri: string) =>
    uploadPublicImage(`businesses/${businessId}/media/`, token, uri, 'photo.jpg', 'Could not upload photo.') as Promise<{ image: MediaImage }>,
  attachMedia: (token: string, businessId: number, id: string, kind: 'product' | 'supplier' | 'business_logo', targetId: string) =>
    request<{ image: MediaImage }>(`businesses/${businessId}/media/${id}/attach/`, 'POST', { kind, target_id: targetId }, token),
  deleteMedia: (token: string, businessId: number, ids: string[]) =>
    request<{ deleted: string[] }>(`businesses/${businessId}/media/delete/`, 'POST', { ids }, token),
  expense: (token: string, businessId: number, transactionId: string) =>
    request<{ transaction: MoneyTransaction & { category_name: string; account_name: string } }>(
      `businesses/${businessId}/money/expenses/${transactionId}/`, 'GET', undefined, token),
  recordAttachments: (token: string, businessId: number, kind: AttachmentKind, recordId: string) =>
    request<{ attachments: RecordAttachment[] }>(`businesses/${businessId}/attachments/${kind}/${recordId}/`, 'GET', undefined, token),
  uploadRecordAttachment,
  downloadRecordAttachment,
  quotations: (token: string, businessId: number, search = '', page = 1) =>
    request<{ quotations: QuotationRecord[]; next_page: number | null }>(`businesses/${businessId}/quotations/?search=${encodeURIComponent(search)}&page=${page}`, 'GET', undefined, token),
  quotation: (token: string, businessId: number, id: string) =>
    request<{ quotation: QuotationRecord }>(`businesses/${businessId}/quotations/${id}/`, 'GET', undefined, token),
  saveQuotation: (token: string, businessId: number, data: QuotationInput, commandId: string, id?: string) =>
    request<{ quotation: QuotationRecord }>(`businesses/${businessId}/quotations/${id ? `${id}/` : ''}`, id ? 'PATCH' : 'POST', data, token, commandId),
  quotationAction: (token: string, businessId: number, id: string, action: 'issue' | 'status' | 'duplicate' | 'convert', data: object, commandId: string) =>
    request<{ quotation?: QuotationRecord; sale_draft?: QuotationSaleDraft }>(`businesses/${businessId}/quotations/${id}/${action}/`, 'POST', data, token, commandId),
  quotationCheckout: (token: string, businessId: number, draftId: string, data: { paid: string; due_date?: string; account_id?: string; customer_id?: string; batch_ids?: (string | null)[]; prices?: string[] }, commandId: string) =>
    request<{ sale: SaleRecord }>(`businesses/${businessId}/quotation-sale-drafts/${draftId}/`, 'POST', data, token, commandId),
  quotationDocumentUrl: (businessId: number, id: string, size: 'a4' | 'a5', output?: 'print' | 'share') =>
    `${apiBaseUrl()}/api/v1/businesses/${businessId}/quotations/${id}/documents/${size}/${output ? `?output=${output}` : ''}`,
  inventorySettings: (token: string, businessId: number, days?: number) =>
    request<{ expiry_warning_days: number }>(`businesses/${businessId}/inventory-settings/`, days === undefined ? 'GET' : 'PATCH',
      days === undefined ? undefined : { expiry_warning_days: days }, token),
  login: (data: { phone: string; password: string }) => request<AuthResult>('auth/login/', 'POST', data),
  requestPasswordChange: (phone: string, token?: string) =>
    request<{ message: string }>('auth/password-change/', 'POST', { phone }, token),
  passwordChangeStatus: (token: string) =>
    request<{ ticket: PasswordChangeTicket | null }>('auth/password-change/', 'GET', undefined, token),
  completePasswordChange: (data: { phone: string; code: string; password: string }, token?: string) =>
    request<{ message: string }>('auth/password-change/complete/', 'POST', data, token),
  me: (token: string) => request<Omit<AuthResult, 'token'>>('auth/me/', 'GET', undefined, token),
  updateAccountProfile: (token: string, name: string) =>
    request<{ user: Account['user'] }>('auth/profile/', 'PATCH', { name }, token),
  uploadAccountAvatar: (token: string, uri: string) =>
    uploadPublicImage('auth/profile/image/', token, uri, 'profile.jpg', 'Could not upload profile photo.') as Promise<{ user: Account['user'] }>,
  removeAccountAvatar: (token: string) =>
    request<{ user: Account['user'] }>('auth/profile/image/', 'DELETE', undefined, token),
  logout: (token: string) => request<{ ok: boolean }>('auth/logout/', 'POST', {}, token),
  businesses: (token: string) => request<{ user: Account['user']; businesses: BusinessProfile[] }>('businesses/', 'GET', undefined, token),
  createBusiness: (token: string, data: { name: string; address: string; phone?: string; opening_cash?: string }, commandId?: string) =>
    request<{ business: BusinessProfile }>('businesses/', 'POST', data, token, commandId),
  businessSwitcherSummary: (token: string) => request<{ businesses: BusinessSwitcherStat[] }>('businesses/switcher-summary/', 'GET', undefined, token),
  dashboardActivity: (token: string, businessId: number) =>
    request<{ activity: DashboardActivityRecord[] }>(`businesses/${businessId}/dashboard-activity/`, 'GET', undefined, token),
  businessProfile: (token: string, businessId: number) => request<{ business: BusinessProfile }>(`businesses/${businessId}/profile/`, 'GET', undefined, token),
  updateBusinessProfile: (token: string, businessId: number, data: { name?: string; phone?: string; address?: string; show_currency_symbol?: boolean; invoice_footer_text?: string; label_print_settings?: LabelPrintSettings; invoice_paper?: 'A4' | 'A5'; receipt_paper?: '58mm' | '80mm' }) => request<{ business: BusinessProfile }>(`businesses/${businessId}/profile/`, 'PATCH', data, token),
  labelCalibrationUrl: (businessId: number) => `${apiBaseUrl()}/api/v1/businesses/${businessId}/label-calibration/`,
  uploadBusinessLogo,
  removeBusinessLogo: (token: string, businessId: number) => request<{ logo_url: null }>(`businesses/${businessId}/logo/`, 'DELETE', undefined, token),
  employees: (token: string, businessId: number) => request<{ employees: Employee[] }>(`businesses/${businessId}/employees/`, 'GET', undefined, token),
  assignEmployeeShop: (token: string, businessId: number, userId: number, shopId: number | null) =>
    request<{ id: number; assigned_shop_id: number | null }>(`businesses/${businessId}/employees/${userId}/shop/`, 'PATCH', { assigned_shop_id: shopId }, token),
  teamRoles: (token: string, businessId: number) =>
    request<{ roles: TeamRole[]; permissions: string[] }>(`businesses/${businessId}/team/roles/`, 'GET', undefined, token),
  inviteEmployee: (token: string, businessId: number, phone: string, roleId: number) =>
    request<{ expires_at: string; delivery: 'sms' | 'manual'; code?: string }>(`businesses/${businessId}/team/invitations/`, 'POST', { phone, role_id: roleId }, token),
  teamInvitations: (token: string, businessId: number) =>
    request<{ invitations: { id: number; phone: string; role: string; status: 'pending' | 'closed' | 'expired' }[] }>(
      `businesses/${businessId}/team/invitations/`, 'GET', undefined, token,
    ),
  requestTeamPhoneChange: (token: string, businessId: number, userId: number, phone: string) =>
    request<{ expires_at: string; delivery: 'sms' | 'manual'; code?: string }>(`businesses/${businessId}/employees/${userId}/phone-change/`, 'POST', { phone }, token),
  confirmTeamVerification: (code: string, password: string, token?: string) =>
    request<{ purpose: 'invite' | 'phone'; business_id: number }>('auth/team-verification/', 'POST', { code, password }, token),
  saveTeamRole: (token: string, businessId: number, data: Pick<TeamRole, 'name' | 'permissions'>, role?: TeamRole) =>
    request<{ role: TeamRole }>(
      `businesses/${businessId}/team/roles/${role ? `${role.id}/` : ''}`,
      role ? 'PATCH' : 'POST', role ? { ...data, revision: role.revision } : data, token,
    ),
  deleteTeamRole: (token: string, businessId: number, roleId: number) =>
    request<{ id: number }>(`businesses/${businessId}/team/roles/${roleId}/`, 'DELETE', undefined, token),
  assignTeamRole: (token: string, businessId: number, userId: number, roleId: number) =>
    request<{ id: number; team_role_id: number }>(`businesses/${businessId}/employees/${userId}/role/`, 'PATCH', { role_id: roleId }, token),
  setEmployeeStatus: (token: string, businessId: number, userId: number, enabled: boolean) =>
    request<{ id: number; is_active: boolean }>(`businesses/${businessId}/employees/${userId}/status/`, 'PATCH', { is_active: enabled }, token),
  setLocationPermission: (token: string, businessId: number, userId: number, enabled: boolean) =>
    request<{ employee: Employee }>(`businesses/${businessId}/employees/${userId}/permissions/`, 'PATCH', { can_manage_locations: enabled }, token),
  setStockPermission: (token: string, businessId: number, userId: number, enabled: boolean) =>
    request<{ employee: Employee }>(`businesses/${businessId}/employees/${userId}/permissions/`, 'PATCH', { can_post_stock: enabled }, token),
  setPurchasePermission: (token: string, businessId: number, userId: number, enabled: boolean) =>
    request<{ employee: Employee }>(`businesses/${businessId}/employees/${userId}/permissions/`, 'PATCH', { can_manage_purchases: enabled }, token),
  suppliers: (token: string, businessId: number, page = 1, search = '') =>
    request<{ suppliers: Supplier[]; next_page: number | null }>(`businesses/${businessId}/suppliers/?page=${page}&search=${encodeURIComponent(search)}`, 'GET', undefined, token),
  supplier: (token: string, businessId: number, id: string) =>
    request<{ supplier: Supplier }>(`businesses/${businessId}/suppliers/${id}/`, 'GET', undefined, token),
  createSupplier: (token: string, businessId: number, data: Partial<Supplier> & { name: string; opening_payable?: string }, commandId: string) =>
    request<{ supplier: Supplier }>(`businesses/${businessId}/suppliers/`, 'POST', data, token, commandId),
  updateSupplier: (token: string, businessId: number, id: string, data: Partial<Supplier>) =>
    request<{ supplier: Supplier }>(`businesses/${businessId}/suppliers/${id}/`, 'PATCH', data, token),
  uploadSupplierImage,
  removeSupplierImage: (token: string, businessId: number, id: string) =>
    request<{ supplier: Supplier }>(`businesses/${businessId}/suppliers/${id}/image/`, 'DELETE', undefined, token),
  supplierActivity: (token: string, businessId: number, id: string, page = 1) =>
    request<{ activity: { id: number; description: string; account: string; debit: string; credit: string; created_at: string }[]; next_page: number | null }>(`businesses/${businessId}/suppliers/${id}/operations/?page=${page}`, 'GET', undefined, token),
  supplierAction: (token: string, businessId: number, id: string, data: SupplierAction, commandId: string) =>
    request<{ operation: { id: string; kind: string; amount: string } }>(`businesses/${businessId}/suppliers/${id}/operations/`, 'POST', data, token, commandId),
  purchases: (token: string, businessId: number, page = 1, supplierId?: string) =>
    request<{ purchases: PurchaseRecord[]; next_page: number | null }>(`businesses/${businessId}/purchases/?page=${page}${supplierId ? `&supplier_id=${supplierId}` : ''}`, 'GET', undefined, token),
  addPurchaseNotes: (token: string, businessId: number, ids: string[], note: string, commandId: string) =>
    request<{ notes: (AddedRecordNote & { record_id: string })[] }>(`businesses/${businessId}/purchases/batch/notes/`, 'POST', { ids, note }, token, commandId),
  purchasePaymentAccounts: (token: string, businessId: number) =>
    request<{ accounts: PurchasePaymentAccount[] }>(`businesses/${businessId}/purchases/payment-accounts/`, 'GET', undefined, token),
  purchase: (token: string, businessId: number, id: string) =>
    request<{ purchase: PurchaseRecord }>(`businesses/${businessId}/purchases/${id}/`, 'GET', undefined, token),
  createPurchase: (token: string, businessId: number, data: PurchaseInput, commandId: string) =>
    request<{ purchase: PurchaseRecord }>(`businesses/${businessId}/purchases/`, 'POST', data, token, commandId),
  updatePurchase: (token: string, businessId: number, id: string, data: PurchaseInput, commandId: string) =>
    request<{ purchase: PurchaseRecord }>(`businesses/${businessId}/purchases/${id}/`, 'PATCH', data, token, commandId),
  completePurchase: (token: string, businessId: number, id: string, data: { paid: string; account_id?: string; due_date?: string }, commandId: string) =>
    request<{ purchase: PurchaseRecord }>(`businesses/${businessId}/purchases/${id}/complete/`, 'POST', data, token, commandId),
  cancelPurchase: (token: string, businessId: number, id: string, reason: string, commandId: string) =>
    request<{ purchase: PurchaseRecord }>(`businesses/${businessId}/purchases/${id}/cancel/`, 'POST', { reason }, token, commandId),
  locations: (token: string, businessId: number) =>
    request<{ locations: StockLocation[]; can_manage_locations: boolean; assigned_shop_id?: number | null }>(`businesses/${businessId}/locations/`, 'GET', undefined, token),
  location: (token: string, businessId: number, locationId: number) =>
    request<{ location: StockLocation; can_manage_locations: boolean }>(`businesses/${businessId}/locations/${locationId}/`, 'GET', undefined, token),
  createLocation: (token: string, businessId: number, data: LocationInput & { opening_cash?: string }, commandId?: string) =>
    request<{ location: StockLocation }>(`businesses/${businessId}/locations/`, 'POST', data, token, commandId),
  updateLocation: (token: string, businessId: number, locationId: number, data: Partial<LocationInput> & { is_active?: boolean }) =>
    request<{ location: StockLocation }>(`businesses/${businessId}/locations/${locationId}/`, 'PATCH', data, token),
  setDefaultLocation: (token: string, businessId: number, locationId: number) =>
    request<{ location: StockLocation }>(`businesses/${businessId}/locations/${locationId}/set-default/`, 'POST', {}, token),
  products: (token: string, businessId: number, options: ProductListOptions = {}) => {
    const query = new URLSearchParams({ search: options.search ?? '', page: String(options.page ?? 1), sort: options.sort ?? 'name' });
    if (options.category) query.set('category', options.category);
    if (options.locationId) query.set('location_id', String(options.locationId));
    if (options.active && options.active !== 'all') query.set('active', options.active);
    if (options.stock && options.stock !== 'all') query.set('stock', options.stock);
    if (options.tracking && options.tracking !== 'all') query.set('tracking', options.tracking);
    return request<{ products: Product[]; next_page: number | null }>(`businesses/${businessId}/products/?${query.toString()}`, 'GET', undefined, token);
  },
  purchaseCatalog: (token: string, businessId: number, search = '', page = 1) =>
    request<{ items: PurchaseCatalogItem[]; next_page: number | null }>(`businesses/${businessId}/products/purchase-catalog/?search=${encodeURIComponent(search)}&page=${page}`, 'GET', undefined, token),
  barcodeLookup: (token: string, businessId: number, code: string, locationId?: number) =>
    request<{ target: BarcodeTarget }>(`businesses/${businessId}/products/barcodes/lookup/?code=${encodeURIComponent(code)}${locationId ? `&location_id=${locationId}` : ''}`, 'GET', undefined, token),
  productBarcodeLabelUrl: (businessId: number, productId: string, options: { variantId?: string; unitId?: string; paper: string; count: number; output?: 'print' | 'share' }) => {
    const query = new URLSearchParams({ paper: options.paper, count: String(options.count) });
    if (options.variantId) query.set('variant_id', options.variantId);
    if (options.unitId) query.set('unit_id', options.unitId);
    if (options.output) query.set('output', options.output);
    return `${apiBaseUrl()}/api/v1/businesses/${businessId}/products/${productId}/barcode-labels/?${query}`;
  },
  ensureProductBarcode: (token: string, businessId: number, productId: string, options: { variant_id?: string; unit_id?: string }) =>
    request<{ barcode: string }>(`businesses/${businessId}/products/${productId}/barcode-labels/`, 'POST', options, token),
  productSummary: (token: string, businessId: number) =>
    request<ProductSummary>(`businesses/${businessId}/products/summary/`, 'GET', undefined, token),
  product: (token: string, businessId: number, id: string) =>
    request<{ product: Product; stock: StockSummary; variants?: Variant[] }>(`businesses/${businessId}/products/${id}/`, 'GET', undefined, token),
  variant: (token: string, businessId: number, productId: string, variantId: string) =>
    request<{ variant: Variant; stock: StockSummary }>(`businesses/${businessId}/products/${productId}/variants/${variantId}/`, 'GET', undefined, token),
  productVariants: (token: string, businessId: number, productId: string) =>
    request<{ variants: Variant[] }>(`businesses/${businessId}/products/${productId}/variants/`, 'GET', undefined, token),
  productAttributes: (token: string, businessId: number, productId: string) =>
    request<{ attributes: ProductAttribute[] }>(`businesses/${businessId}/products/${productId}/attributes/`, 'GET', undefined, token),
  createVariant: (token: string, businessId: number, productId: string, data: VariantInput, commandId: string) =>
    request<{ variant: Variant }>(`businesses/${businessId}/products/${productId}/variants/`, 'POST', data, token, commandId),
  updateVariant: (token: string, businessId: number, productId: string, variantId: string,
    data: Partial<Pick<Variant, 'sku' | 'barcode' | 'purchase_price' | 'retail_price' | 'wholesale_price' | 'minimum_stock' | 'is_active' | 'selections'>>) =>
    request<{ variant: Variant }>(`businesses/${businessId}/products/${productId}/variants/${variantId}/`, 'PATCH', data, token),
  createProduct: (token: string, businessId: number, data: ProductInput & { opening_stock?: { quantity: string; unit_cost: string; location_id?: number; lot_code?: string; expires_on?: string } }, commandId: string) =>
    request<{ product: Product }>(`businesses/${businessId}/products/`, 'POST', data, token, commandId),
  updateProduct: (token: string, businessId: number, id: string, data: Partial<ProductInput>, commandId?: string) =>
    request<{ product: Product }>(`businesses/${businessId}/products/${id}/`, 'PATCH', data, token, commandId),
  bulkEditor: (token: string, businessId: number, page = 1, search = '') =>
    request<{ products: Product[]; page: number; next_page: number | null;
      permissions: import('@/features/products/bulk-editor-rules').BulkPermissions;
      categories: { id: string; name: string; parent_id: string | null }[];
      suppliers: { id: string; name: string }[];
    }>(`businesses/${businessId}/products/bulk-editor/?page=${page}&search=${encodeURIComponent(search)}`, 'GET', undefined, token),
  updateCatalogRow: (token: string, businessId: number, productId: string, variantId: string | undefined,
    data: Record<string, unknown>, commandId?: string) =>
    request<{ product?: Product; variant?: Variant }>(
      `businesses/${businessId}/products/${productId}/${variantId ? `variants/${variantId}/` : ''}`,
      'PATCH', data, token, commandId),
  categories: (token: string, businessId: number) =>
    request<{ categories: Category[] }>(`businesses/${businessId}/categories/`, 'GET', undefined, token),
  createCategory: (token: string, businessId: number, name: string, parent: string | null) =>
    request<{ category: Category }>(`businesses/${businessId}/categories/`, 'POST', { name, parent }, token),
  uploadProductImage: uploadImage,
  removeProductImage: (token: string, businessId: number, id: string) =>
    request<{ product: Product }>(`businesses/${businessId}/products/${id}/image/`, 'DELETE', undefined, token),
  manualReceipt: (token: string, businessId: number, data: { product_id: string; variant_id?: string; location_id: number; quantity: string; unit_cost: string; reason: string; financial_reason: 'owner_contribution' | 'count_gain'; batch_id?: string; unit_id?: string }, commandId: string) =>
    request<{ movement_id: string }>(`businesses/${businessId}/stock/receipts/`, 'POST', data, token, commandId),
  adjustment: (token: string, businessId: number, data: { product_id: string; variant_id?: string; location_id: number; quantity: string; increase: boolean; unit_cost?: string; reason: string; financial_reason: 'owner_contribution' | 'count_gain' | 'shortage' | 'opening_correction'; opening_movement_id?: string; batch_id?: string; unit_id?: string }, commandId: string) =>
    request<{ movement_id: string }>(`businesses/${businessId}/stock/adjustments/`, 'POST', data, token, commandId),
  locationStock: (token: string, businessId: number, locationId: number) =>
    request<{ stock: { product_id: string; name: string; quantity: string; unit: string }[] }>(`businesses/${businessId}/locations/${locationId}/stock/`, 'GET', undefined, token),
  locationOverview: (token: string, businessId: number, locationId: number) =>
    request<LocationOverview>(`businesses/${businessId}/locations/${locationId}/overview/`, 'GET', undefined, token),
  locationRecentMovements: (token: string, businessId: number, locationId: number, page: number) =>
    request<{ movements: LocationMovement[]; next_page: number | null }>(`businesses/${businessId}/locations/${locationId}/movements/?page=${page}`, 'GET', undefined, token),
  locationMovements: (token: string, businessId: number, locationId: number) =>
    request<{ movements: { id: string; product_id: string; name: string; type: string; quantity_change: string; created_at: string }[] }>(`businesses/${businessId}/locations/${locationId}/movements/`, 'GET', undefined, token),
  productUnits: (token: string, businessId: number, id: string, variantId?: string) =>
    request<{ base_unit: string; units: ProductUnit[] }>(`businesses/${businessId}/products/${id}/units/${variantId ? `?variant_id=${variantId}` : ''}`, 'GET', undefined, token),
  createProductUnit: (token: string, businessId: number, id: string, data: { name: string; factor: string; selling_price?: string | null; variant_id?: string }) =>
    request<{ unit: ProductUnit }>(`businesses/${businessId}/products/${id}/units/`, 'POST', data, token),
  productBatches: (token: string, businessId: number, id: string, variantId?: string) =>
    request<{ batches: StockBatch[] }>(`businesses/${businessId}/products/${id}/batches/${variantId ? `?variant_id=${variantId}` : ''}`, 'GET', undefined, token),
  productMovements: (token: string, businessId: number, id: string, variantId?: string, openingOnly = false) => {
    const query = new URLSearchParams();
    if (variantId) query.set('variant_id', variantId);
    if (openingOnly) query.set('type', 'opening');
    return request<{ movements: ProductMovement[] }>(`businesses/${businessId}/products/${id}/movements/${query.size ? `?${query}` : ''}`, 'GET', undefined, token);
  },
  auditEvents: (token: string, businessId: number, options: { productId?: string; locationId?: number; page?: number } = {}) => {
    const query = new URLSearchParams({ page: String(options.page ?? 1) });
    if (options.productId) query.set('product_id', options.productId);
    if (options.locationId) query.set('location_id', String(options.locationId));
    return request<{ events: AuditEvent[]; next_page: number | null }>(`businesses/${businessId}/audit/?${query.toString()}`, 'GET', undefined, token);
  },
  createBatch: (token: string, businessId: number, id: string, data: { lot_code: string; expires_on?: string | null; variant_id?: string }) =>
    request<{ batch: StockBatch }>(`businesses/${businessId}/products/${id}/batches/`, 'POST', data, token),
  waste: (token: string, businessId: number, data: { product_id: string; variant_id?: string; location_id: number; quantity: string; reason: string; batch_id?: string; unit_id?: string }, commandId: string) =>
    request<{ movement_id: string }>(`businesses/${businessId}/stock/waste/`, 'POST', data, token, commandId),
  transferList: (token: string, businessId: number, data: { location_id: number; destination_id: number; lines: TransferLine[] }, commandId: string) =>
    request<{ reference_id: string }>(`businesses/${businessId}/stock/transfers/`, 'POST', data, token, commandId),
  transfer: (token: string, businessId: number, data: { product_id: string; variant_id?: string; location_id: number; destination_id: number; quantity: string; batch_id?: string; unit_id?: string }, commandId: string) =>
    request<{ reference_id: string }>(`businesses/${businessId}/stock/transfers/`, 'POST', data, token, commandId),
  fefo: (token: string, businessId: number, id: string, locationId: number) =>
    request<{ recommended_batch_ids: string[] }>(`businesses/${businessId}/products/${id}/fefo/?location_id=${locationId}`, 'GET', undefined, token),
  moneyAccounts: (token: string, businessId: number, purpose?: 'in' | 'out' | 'expense' | 'transfer' | 'ledger') =>
    request<{ accounts: MoneyAccount[]; available_money: string; ledger_accounts: { id: string; code?: string; name: string; type: string; system_managed?: boolean; balance: string }[]; party_accounts: { id: string; code: string; name: string; type: string; balance: string; contact_id: string; contact_name: string; party_type: 'customer' | 'supplier' }[]; income_accounts: { id: string; name: string; balance: string }[]; posted_revenue: string }>(`businesses/${businessId}/money/accounts/${purpose ? `?purpose=${purpose}` : ''}`, 'GET', undefined, token),
  createMoneyAccount: (token: string, businessId: number, data: { name: string; kind: MoneyAccount['kind']; masked_reference?: string; opening_balance?: string }, commandId: string) =>
    request<{ account: MoneyAccount }>(`businesses/${businessId}/money/accounts/`, 'POST', data, token, commandId),
  moneyReasons: (token: string, businessId: number, kind: string) =>
    request<{ reasons: string[] }>(`businesses/${businessId}/money/transactions/?reasons_for=${encodeURIComponent(kind)}`, 'GET', undefined, token),
  moneyTransactions: (token: string, businessId: number) =>
    request<{ transactions: MoneyTransaction[] }>(`businesses/${businessId}/money/transactions/`, 'GET', undefined, token),
  moneyAccountLedger: (token: string, businessId: number, accountId: string, startDate?: string, endDate?: string) => {
    const query = new URLSearchParams(); if (startDate) query.set('start_date', startDate); if (endDate) query.set('end_date', endDate);
    return request<{ account: MoneyAccount & { type?: string }; opening_balance: string; total_in: string; total_out: string; total_debit: string; total_credit: string; change: string; closing_balance: string; transactions: MoneyLedgerEntry[]; truncated: boolean }>(`businesses/${businessId}/money/accounts/${accountId}/ledger/${query.size ? `?${query}` : ''}`, 'GET', undefined, token);
  },
  financialSummary: (token: string, businessId: number, startDate: string, endDate: string, groupBy: 'day' | 'month' | 'year', preview = false) =>
    request<FinancialSummary>(`businesses/${businessId}/reports/financial-summary/?start_date=${startDate}&end_date=${endDate}&group_by=${groupBy}${preview ? '&view=document' : ''}`, 'GET', undefined, token),
  report: (token: string, businessId: number, name: string, params: URLSearchParams) =>
    request<ReportResponse & { document?: ReportDocument }>(`businesses/${businessId}/reports/${name}/?${params}`, 'GET', undefined, token),
  reportSales: (token: string, businessId: number, params: URLSearchParams) =>
    request<ReportSalesResponse>(`businesses/${businessId}/reports/sales/?${params}`, 'GET', undefined, token),
  reportAccounts: (token: string, businessId: number, search: string) =>
    request<{ accounts: ReportAccount[]; more: boolean }>(`businesses/${businessId}/reports/ledger-accounts/?q=${encodeURIComponent(search)}`, 'GET', undefined, token),
  reportExportUrl: (businessId: number, name: string, params: URLSearchParams, format: ReportFormat) => {
    const query = new URLSearchParams(params);
    query.delete('page');
    query.delete('view');
    query.set('format', format);
    return `${apiBaseUrl()}/api/v1/businesses/${businessId}/reports/${name}/export/?${query}`;
  },
  rescheduleDue: (token: string, businessId: number, kind: 'sale' | 'purchase', id: string, dueDate: string, reason: string, commandId: string) =>
    request<{ change_id: number; due_date: string; effective_on: string }>(`businesses/${businessId}/dues/${kind}/${id}/reschedule/`, 'POST', { due_date: dueDate, reason }, token, commandId),
  postMoneyTransaction: (token: string, businessId: number, data: { custom_reason?: string; kind: string; amount: string; account_id: string; destination_id?: string; contact_id?: string; category_id?: number; note?: string; reference?: string; event_date?: string }, commandId: string) =>
    request<{ transaction: MoneyTransaction }>(`businesses/${businessId}/money/transactions/`, 'POST', data, token, commandId),
  reverseMoneyTransaction: (token: string, businessId: number, id: string, reason: string, commandId: string) =>
    request<{ reversal_id: string }>(`businesses/${businessId}/money/transactions/${id}/reverse/`, 'POST', { reason }, token, commandId),
  expenseCategories: (token: string, businessId: number, posting = false) =>
    request<{ categories: { id: number; name: string; type?: string }[] }>(`businesses/${businessId}/money/expense-categories/${posting ? '?purpose=posting' : ''}`, 'GET', undefined, token),
  incomeCategories: (token: string, businessId: number, posting = false) =>
    request<{ categories: { id: number; name: string; type?: string; can_edit: boolean }[] }>(`businesses/${businessId}/money/income-categories/${posting ? '?purpose=posting' : ''}`, 'GET', undefined, token),
  createFinancialCategory: (token: string, businessId: number, type: 'expense' | 'income', name: string) =>
    request<{ category: { id: number; name: string; type: string } }>(`businesses/${businessId}/money/${type}-categories/`, 'POST', { name, type }, token),
  renameIncomeCategory: (token: string, businessId: number, categoryId: number, name: string) =>
    request<{ category: { id: number; name: string; type: string } }>(`businesses/${businessId}/money/income-categories/${categoryId}/`, 'PATCH', { name }, token),
  contacts: (token: string, businessId: number, page = 1, search = '', role: 'all' | 'customer' | 'supplier' = 'all') =>
    request<{ contacts: Contact[]; next_page: number | null }>(`businesses/${businessId}/contacts/?page=${page}&search=${encodeURIComponent(search)}&role=${role}`, 'GET', undefined, token),
  createContact: (token: string, businessId: number, data: { name?: string; phone?: string; customer_type?: 'regular' | 'wholesale'; address?: string; district?: string; area?: string; notes?: string; is_customer: boolean; is_supplier: boolean }) =>
    request<{ contact: Contact }>(`businesses/${businessId}/contacts/`, 'POST', data, token),
  contact: (token: string, businessId: number, id: string) =>
    request<{ contact: Contact; statement: { date: string; description: string; kind: string; debit: string; credit: string }[] }>(`businesses/${businessId}/contacts/${id}/`, 'GET', undefined, token),
  sales: (token: string, businessId: number, customerId?: string, page = 1) =>
    request<{ sales: SaleRecord[]; next_page: number | null }>(`businesses/${businessId}/sales/?page=${page}${customerId ? `&customer_id=${encodeURIComponent(customerId)}` : ''}`, 'GET', undefined, token),
  addSaleNotes: (token: string, businessId: number, ids: string[], note: string, commandId: string) =>
    request<{ notes: (AddedRecordNote & { record_id: string })[] }>(`businesses/${businessId}/sales/batch/notes/`, 'POST', { ids, note }, token, commandId),
  salesHubSummary: (token: string, businessId: number) =>
    request<SalesHubSummary>(`businesses/${businessId}/sales/hub-summary/`, 'GET', undefined, token),
  salesOptions: (token: string, businessId: number, includeContacts = true, purpose?: 'collection' | 'refund') =>
    request<{ accounts: MoneyAccount[]; contacts: Contact[]; categories: { id: number; name: string }[] }>(
      `businesses/${businessId}/sales/options/${purpose ? `?purpose=${purpose}` : includeContacts ? '' : '?include_contacts=false'}`,
      'GET', undefined, token,
    ),
  createSalesIncomeCategory: (token: string, businessId: number, name: string) =>
    request<{ category: { id: number; name: string } }>(`businesses/${businessId}/sales/options/`, 'POST', { name }, token),
  createSalesCustomer: (token: string, businessId: number, data: { phone: string; name?: string; address?: string; district?: string; area?: string; notes?: string }) =>
    request<{ customer: Contact; existing: boolean }>(`businesses/${businessId}/sales/customers/`, 'POST', data, token),
  quotationCustomers: (token: string, businessId: number, search = '', page = 1) =>
    request<{ customers: Pick<Contact, 'id' | 'name' | 'phone' | 'address' | 'area' | 'district'>[]; next_page: number | null }>(`businesses/${businessId}/sales/customers/?search=${encodeURIComponent(search)}&page=${page}`, 'GET', undefined, token),
  createSale: (token: string, businessId: number, data: CheckoutPayload, commandId: string) =>
    request<{ sale: SaleRecord }>(`businesses/${businessId}/sales/`, 'POST', data, token, commandId),
  saleCommandStatus: (token: string, businessId: number, commandId: string) =>
    request<{ status: 'confirmed'; request_hash: string; sale: SaleRecord }>(`businesses/${businessId}/sales/commands/${commandId}/`, 'GET', undefined, token),
  sale: (token: string, businessId: number, saleId: string) =>
    request<{ sale: SaleRecord }>(`businesses/${businessId}/sales/${saleId}/payments/`, 'GET', undefined, token),
  collectSalePayment: (token: string, businessId: number, saleId: string, data: { amount: string; account_id: string }, commandId: string) =>
    request<{ sale: SaleRecord }>(`businesses/${businessId}/sales/${saleId}/payments/`, 'POST', data, token, commandId),
  cancelSale: (token: string, businessId: number, saleId: string, reason: string, commandId: string) =>
    request<{ sale: SaleRecord }>(`businesses/${businessId}/sales/${saleId}/cancel/`, 'POST', { reason }, token, commandId),
  returnSale: (token: string, businessId: number, saleId: string, data: { reason: string; credit_delivery_fee?: boolean; credit_service?: boolean; lines: { line_id: number; quantity: string }[] }, commandId: string) =>
    request<{ sale: SaleRecord; return_id: string }>(`businesses/${businessId}/sales/${saleId}/returns/`, 'POST', data, token, commandId),
  receiveSaleReturn: (token: string, businessId: number, saleId: string, returnId: string, data: { return_line_id: number; product_id: string; variant_id: string; batch_id: string | null; quantity: string; location_id: number; condition: 'sellable' | 'damaged' | 'inspection'; received_confirmed: true; evidence_reference: string }, commandId: string) =>
    request<{ sale: SaleRecord; receipt_id: string }>(`businesses/${businessId}/sales/${saleId}/returns/${returnId}/receipts/`, 'POST', data, token, commandId),
  decideSaleReturn: (token: string, businessId: number, saleId: string, returnId: string, receiptId: string, data: { action: 'restocked' | 'written_off' | 'returned_to_supplier'; decision_confirmed: true; evidence_reference: string; supplier_id: string | null }, commandId: string) =>
    request<{ sale: SaleRecord; disposition_id: string }>(`businesses/${businessId}/sales/${saleId}/returns/${returnId}/receipts/${receiptId}/dispositions/`, 'POST', data, token, commandId),
  refundSaleReturn: (token: string, businessId: number, saleId: string, returnId: string, data: { amount: string; account_id: string; refund_confirmed: true; confirmation_reference: string }, commandId: string) =>
    request<{ sale: SaleRecord; refund_id: string }>(`businesses/${businessId}/sales/${saleId}/returns/${returnId}/refunds/`, 'POST', data, token, commandId),
  documentUrl: (businessId: number, saleId: string, kind: 'invoice' | 'receipt' | 'label' | 'challan', paper?: string, output?: 'print' | 'share') => {
    const query = new URLSearchParams();
    if (paper) query.set('paper', paper);
    if (output) query.set('output', output);
    return `${apiBaseUrl()}/api/v1/businesses/${businessId}/sales/${saleId}/documents/${kind}/${query.size ? `?${query}` : ''}`;
  },
  batchDocumentUrl: (businessId: number, type: 'sale' | 'purchase', kind: 'invoice' | 'label' | 'summary' | 'challan', ids: string[], output?: 'print' | 'share') =>
    `${apiBaseUrl()}/api/v1/businesses/${businessId}/${type === 'sale' ? 'sales' : 'purchases'}/batch/documents/${kind}/?${ids.map(id => `id=${encodeURIComponent(id)}`).join('&')}${output ? `&output=${output}` : ''}`,
};

export type TransferLine = {
  product_id: string;
  variant_id?: string;
  quantity: string;
  batch_id?: string;
  unit_id?: string;
};
