import { Fragment, useState, type ReactNode } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';

import { AppText as Text } from '@/components/app-text';
import type { ReportDocument, ReportValue, ReportValueKind } from './document-types';

type RowAction = { label: string; onPress: () => void };
const isNumeric = (kind: ReportValueKind) => kind === 'money' || kind === 'quantity';

function display(value: ReportValue, kind: ReportValueKind) {
  if (value === null || value === '') return '—';
  if (!isNumeric(kind)) return String(value);
  const text = String(value);
  const [whole, fraction = ''] = text.replace(/^-/, '').split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  const decimals = fraction.replace(/0+$/, '').padEnd(kind === 'money' ? 2 : 0, '0');
  const number = decimals ? `${grouped}.${decimals}` : grouped;
  return text.startsWith('-') ? `(${number})` : number;
}

function columnWidth(column: ReportDocument['columns'][number]) {
  if (column.kind === 'date') return 116;
  if (isNumeric(column.kind)) return Math.max(116, column.label.length * 7 + 22);
  if (column.key === 'description') return 236;
  if (['name', 'contact_name', 'customer_name', 'document_reference'].includes(column.key)) return 166;
  return Math.max(118, column.label.length * 7 + 22);
}

export function ReportDocumentPreview({ document: report, downloads, recordLimit, getRowAction,
  getSecondaryAction, renderAfterRow, unavailable = false }: {
  document: ReportDocument;
  downloads?: ReactNode;
  recordLimit?: number;
  getRowAction?: (index: number) => RowAction | undefined;
  getSecondaryAction?: (index: number) => RowAction | undefined;
  renderAfterRow?: (index: number) => ReactNode;
  unavailable?: boolean;
}) {
  const [viewport, setViewport] = useState(0);
  const { columns } = report;
  const records = report.records.slice(0, recordLimit);
  const widths = columns.map(columnWidth);
  const actionWidth = getSecondaryAction ? 126 : 0;
  const minimumWidth = widths.reduce((sum, width) => sum + width, actionWidth);
  const preferredLink = ['document_reference', 'sale_number', 'number', 'name', 'date', 'period_label']
    .map((key) => columns.findIndex((column) => column.key === key)).find((index) => index >= 0) ?? 0;

  return <View style={styles.paper}>
    <View style={styles.masthead}>
      <View style={styles.brand}>
        {!!report.logo && <Image source={{ uri: report.logo }} resizeMode="contain" style={styles.logo}
          accessibilityLabel={`${report.business} logo`} />}
        <View style={styles.identity}>
          <Text style={styles.business}>{report.business}</Text>
          <Text accessibilityRole="header" style={styles.title}>{report.title}</Text>
        </View>
      </View>
      <View style={styles.metadata}>
        <Text style={styles.meta}>{report.period}{report.currency ? ` · ${report.currency}` : ''}</Text>
        {!!report.issued_on && <Text style={styles.meta}>Issue date · {report.issued_on}</Text>}
        {report.filters.map(([label, value]) => <Text key={label} style={styles.meta}>{label} · {value}</Text>)}
      </View>
      {downloads}
    </View>
    {report.notices.map((notice) => <Text key={notice} accessibilityRole="alert" style={styles.notice}>{notice}</Text>)}
    {report.summary.length > 0 && <View style={styles.summary}>
      {report.summary.map((line) => <View key={line.label} style={[styles.summaryRow, line.emphasis && styles.summaryEmphasis]}>
        <Text style={[styles.summaryLabel, line.emphasis && styles.strong]}>{line.label}</Text>
        <Text style={[styles.number, line.emphasis && styles.strong]}>{display(line.value, line.kind)}</Text>
      </View>)}
    </View>}
    {!unavailable && <>
      <Text accessibilityRole="header" style={styles.section}>{report.section}</Text>
      {records.length ? <View style={styles.tableFrame} onLayout={(event) => setViewport(event.nativeEvent.layout.width)}>
        <ScrollView horizontal showsHorizontalScrollIndicator keyboardShouldPersistTaps="handled">
          <View style={{ width: Math.max(viewport, minimumWidth) }}>
            <View style={[styles.row, styles.header]}>
              {columns.map((column, index) => <Text key={column.key} style={[styles.cell, styles.columnHeader,
                { width: widths[index] }, isNumeric(column.kind) && styles.alignRight]}>{column.label}</Text>)}
              {!!actionWidth && <Text style={[styles.columnHeader, styles.actionCell]}>Actions</Text>}
            </View>
            {records.map(({ index, values, group }, rowIndex) => {
              const action = getRowAction?.(index);
              const secondary = getSecondaryAction?.(index);
              return <Fragment key={index}>
                <View style={[styles.row, rowIndex % 2 === 1 && styles.alternate,
                  !!group && records[rowIndex - 1]?.group !== group && styles.groupStart]}>
                  {columns.map((column, colIndex) => {
                    const value = display(values[colIndex], column.kind);
                    const cellStyle = [styles.cell, { width: widths[colIndex] }];
                    return action && colIndex === preferredLink
                      ? <Pressable key={column.key} accessibilityRole="link" accessibilityLabel={action.label}
                        onPress={action.onPress} style={cellStyle}><Text style={styles.link}>{value}</Text></Pressable>
                      : <Text key={column.key} style={[...cellStyle, styles.body,
                        isNumeric(column.kind) && styles.number]}>{value}</Text>;
                  })}
                  {!!actionWidth && <View style={styles.actionCell}>{secondary &&
                    <Pressable accessibilityRole="button" accessibilityLabel={secondary.label} onPress={secondary.onPress}>
                      <Text style={styles.link}>Reschedule</Text>
                    </Pressable>}
                  </View>}
                </View>
                {renderAfterRow && <View style={viewport > 0 ? { width: viewport } : undefined}>{renderAfterRow(index)}</View>}
              </Fragment>;
            })}
          </View>
        </ScrollView>
      </View> : <Text style={styles.empty}>No records match these filters.</Text>}
    </>}
  </View>;
}

const styles = StyleSheet.create({
  paper: { minWidth: 0, backgroundColor: '#FFFFFF', borderRadius: 14, borderWidth: 1, borderColor: '#DCE6E2', overflow: 'hidden', padding: 16, gap: 14 },
  masthead: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12, borderBottomWidth: 1, borderBottomColor: '#DCE6E2', paddingBottom: 15 },
  brand: { width: '100%', flexDirection: 'row', alignItems: 'center', gap: 12 },
  logo: { width: 86, height: 48 },
  identity: { flex: 1, minWidth: 0, gap: 4 },
  metadata: { flexGrow: 1, flexShrink: 1 },
  business: { color: '#006D64', fontSize: 13, fontWeight: '800' },
  title: { color: '#15211F', fontSize: 23, fontWeight: '800' },
  meta: { color: '#52635E', fontSize: 12, lineHeight: 18 },
  notice: { backgroundColor: '#FFF1D6', color: '#744C12', padding: 11, borderRadius: 6, fontSize: 13 },
  summary: { borderWidth: 1, borderColor: '#DCE6E2', borderRadius: 8, overflow: 'hidden' },
  summaryRow: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingVertical: 8, paddingHorizontal: 12, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: '#DCE6E2' },
  summaryLabel: { flexShrink: 1, color: '#17322F', fontSize: 13 },
  summaryEmphasis: { backgroundColor: '#E8F4F0' },
  strong: { color: '#006D64', fontSize: 13, fontWeight: '800' },
  section: { color: '#17322F', fontSize: 15, fontWeight: '800' },
  tableFrame: { borderWidth: 1, borderColor: '#D7E4DF', borderRadius: 7, overflow: 'hidden' },
  row: { flexDirection: 'row', borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: '#D7E4DF', minHeight: 43 },
  header: { backgroundColor: '#006D64' },
  alternate: { backgroundColor: '#F5F8F7' },
  groupStart: { borderTopWidth: 1, borderTopColor: '#006D64' },
  cell: { flexGrow: 1, paddingHorizontal: 10, paddingVertical: 10, minHeight: 43 },
  actionCell: { width: 126, paddingHorizontal: 10, paddingVertical: 10 },
  columnHeader: { color: '#FFFFFF', fontSize: 12, fontWeight: '800' },
  body: { color: '#17322F', fontSize: 13, lineHeight: 19 },
  alignRight: { textAlign: 'right' },
  number: { color: '#17322F', fontSize: 13, fontVariant: ['tabular-nums'], textAlign: 'right' },
  link: { color: '#006D64', fontSize: 13, fontWeight: '700', textDecorationLine: 'underline' },
  empty: { color: '#52635E', fontSize: 13, paddingVertical: 10 },
});
