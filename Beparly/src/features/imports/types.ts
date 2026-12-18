export type ImportKind = 'products' | 'variants' | 'packaging' | 'categories' | 'customers' | 'suppliers' | 'locations';
export type ImportFormat = 'xlsx' | 'csv';
export type ImportField = { key: string; label: string; required: boolean; example: string; help: string };
export type ImportType = { kind: ImportKind; label: string; description: string; prerequisites: string; fields: ImportField[] };
export type ImportStatus = 'ready' | 'confirmation' | 'created' | 'role_added' | 'rejected';
export type ImportChoice = { value: string; label: string };
export type ImportItem = {
  position: number;
  rows: { number: number; values: Record<string, string> }[];
  status: ImportStatus;
  issues: { row: number; field: string; message: string; choices?: ImportChoice[] }[];
  contact: { id: string; name: string; phone: string; is_customer: boolean; is_supplier: boolean } | null;
  review?: {
    product?: { id: string; name: string };
    new_category?: string;
    new_supplier?: string;
    stock?: { quantity: string; location: string }[];
  };
  result_ids: string[];
};
export type ImportSummary = { id: string; kind: ImportKind; filename: string; status: 'review' | 'importing' | 'completed'; created_at: string };
export type ImportSession = ImportSummary & {
  totals: Record<ImportStatus, number>; approved_contacts: string[];
  additions?: { new_category: string[]; new_supplier: string[] };
  page: number; pages: number; items: ImportItem[];
};
