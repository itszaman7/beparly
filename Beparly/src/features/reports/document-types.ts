export type ReportValue = string | number | null;
export type ReportValueKind = 'text' | 'date' | 'money' | 'quantity';
export type ReportFormat = 'pdf' | 'xlsx';

export type ReportDocument = {
  business: string;
  title: string;
  period: string;
  issued_on: string;
  logo: string | null;
  currency: string | null;
  filters: [string, string][];
  notices: string[];
  summary: { label: string; value: string; kind: ReportValueKind; emphasis: boolean }[];
  section: string;
  columns: { key: string; label: string; kind: ReportValueKind }[];
  records: { index: number; values: ReportValue[]; group?: string }[];
};
