export const permissionGroups: Record<string, string> = {
  team: 'Team', sales: 'Sales', quotations: 'Quotations', purchases: 'Purchases',
  stock: 'Stock', catalog: 'Products', contacts: 'Contacts', money: 'Money',
  dues: 'Dues', reports: 'Reports', settings: 'Settings', audit: 'Audit',
  attachments: 'Attachments', media: 'Media',
};
export const starterRoles = [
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

export const permissionCopy: Record<string, { label: string; description: string }> = {
  'team.suspend': {
    label: 'Pause or restore staff access',
    description: 'Block a staff member from using this business in the app, or let them back in.',
  },
  'team.assign': {
    label: 'Assign roles and shops to staff',
    description: 'Assign a role and choose the shop where a staff member records entries.',
  },
  'team.view': {
    label: 'See the staff list',
    description: 'Open the list of staff and see their roles and access status.',
  },
  'team.invite': {
    label: 'Invite new staff',
    description: 'Invite someone to join this business using their phone number.',
  },
  'team.change_phone': {
    label: 'Start a staff phone number change',
    description: 'Start the process to replace the phone number a staff member uses to sign in.',
  },
  'money.balances': {
    label: 'See money account balances',
    description: 'See how much money is recorded in each cash, bank or mobile wallet account.',
  },
  'money.history': {
    label: 'See money and expense history',
    description: 'See past money records, including shop expenses and transfers.',
  },
  'money.ledger': {
    label: 'See detailed account history',
    description: 'Open an individual account and see the entries that changed its balance.',
  },
  'money.in': {
    label: 'Record other money received',
    description: 'Record money such as cash added by the owner or an advance from a customer.',
  },
  'money.out': {
    label: 'Record other money paid out',
    description: 'Record money such as an owner withdrawal or an advance paid to a supplier.',
  },
  'money.expense': {
    label: 'Record shop expenses',
    description: 'Enter costs such as rent, electricity or transport.',
  },
  'money.transfer': {
    label: 'Move money between accounts',
    description: 'Record a transfer, such as depositing cash from the shop into the bank.',
  },
  'money.manage_accounts': {
    label: 'Add money accounts',
    description: 'Set up an account for cash, a bank account or a mobile wallet.',
  },
  'money.manage_categories': {
    label: 'Manage money categories',
    description: 'Set up groups for income and expenses, such as rent or transport.',
  },
  'money.reverse': {
    label: 'Undo a money entry',
    description: 'Reverse a money entry entered by mistake. The original entry stays in the history.',
  },
  'reports.financial': {
    label: 'See financial reports and stock value',
    description: 'See the business’s financial reports and how much its current stock is worth.',
  },
  'reports.sales': {
    label: 'See business sales reports',
    description: 'Open reports that summarise sales for the business.',
  },
  'reports.stock': {
    label: 'See stock reports',
    description: 'Open reports showing current stock levels.',
  },
  'reports.purchases': {
    label: 'See purchase reports',
    description: 'Open reports that summarise what the business bought.',
  },
  'dues.customer_view': {
    label: 'See what customers owe (বাকি)',
    description: 'See how much customers still need to pay the business.',
  },
  'dues.supplier_view': {
    label: 'See what you owe suppliers',
    description: 'See how much the business still needs to pay suppliers.',
  },
  'dues.customer_reschedule': {
    label: 'Change a customer’s due date',
    description: 'Set a new date for a customer to pay an outstanding amount.',
  },
  'dues.supplier_reschedule': {
    label: 'Change a supplier’s due date',
    description: 'Set a new date for the business to pay an outstanding amount to a supplier.',
  },
  'sales.view_own': {
    label: 'See their own sales',
    description: 'See sales recorded by this staff member.',
  },
  'sales.view_all': {
    label: 'See everyone’s sales',
    description: 'See sales recorded by any staff member in this business.',
  },
  'sales.post': {
    label: 'Confirm and save sales',
    description: 'Finish a sale and record the items sold. A customer can pay later if the sale is saved as বাকি.',
  },
  'sales.checkout_payment': {
    label: 'Record payment on a new sale',
    description: 'Use with Confirm and save sales to record full or part payment when saving a sale. With this switch off, staff can save the sale as বাকি, with the full amount due.',
  },
  'sales.collect': {
    label: 'Record payment for an earlier sale',
    description: 'When a customer comes back to pay some or all of their বাকি, record the payment against the saved sale.',
  },
  'sales.refund': {
    label: 'Record money refunded to a customer',
    description: 'Record money paid back to a customer, for example after a return.',
  },
  'sales.cancel': {
    label: 'Cancel an unfinished sale',
    description: 'Cancel a sale that is still saved as a draft.',
  },
  'sales.credit': {
    label: 'Record credit for a sales return',
    description: 'Record how much the customer is owed for returned items. Use the refund permission to record money paid back.',
  },
  'sales.receive_return': {
    label: 'Log goods returned by customers',
    description: 'Record which items came back from a customer and how many.',
  },
  'sales.return_disposition': {
    label: 'Choose what to do with returned goods',
    description: 'After checking returned items, choose how to handle them, such as putting sellable items back in stock.',
  },
  'stock.locations': {
    label: 'Manage shops and godowns',
    description: 'Set up and update places where the business keeps stock.',
  },
  'stock.receive': {
    label: 'Add incoming stock by hand',
    description: 'Record goods coming into a shop or godown directly from the Stock screen.',
  },
  'stock.transfer': {
    label: 'Move stock between locations',
    description: 'Record goods moved from one shop or godown to another.',
  },
  'stock.adjust': {
    label: 'Correct stock quantities',
    description: 'Update the recorded quantity when a physical count shows a difference.',
  },
  'stock.waste': {
    label: 'Record damaged or wasted stock',
    description: 'Take damaged, spoiled or unusable items out of available stock.',
  },
  'stock.tracking': {
    label: 'Change how stock is tracked',
    description: 'Choose how the app tracks quantities for stock items.',
  },
  'stock.view': {
    label: 'See stock quantities',
    description: 'Check how many items are available in the shop or godown.',
  },
  'stock.movements': {
    label: 'See stock changes',
    description: 'Check when goods came in, went out or moved between locations.',
  },
  'catalog.create': {
    label: 'Add products',
    description: 'Create a product record for a new item the business buys or sells.',
  },
  'catalog.edit': {
    label: 'Edit product details and photos',
    description: 'Update details such as a product’s name or photo.',
  },
  'catalog.categories': {
    label: 'Manage product groups',
    description: 'Organise items into groups such as groceries or clothing.',
  },
  'catalog.variants': {
    label: 'Manage sizes, colours and other options',
    description: 'Set up different versions of the same product, such as small and large shirts.',
  },
  'catalog.packaging': {
    label: 'Manage packs and cartons',
    description: 'Set up how items are packed, such as 12 pieces in a carton.',
  },
  'catalog.batches': {
    label: 'Manage product batches',
    description: 'Keep separate records for groups of the same product identified by a batch number.',
  },
  'catalog.barcode': {
    label: 'Assign barcodes for labels',
    description: 'Set a barcode for an item, a product option or a pack when preparing its label.',
  },
  'catalog.view': {
    label: 'See the product list',
    description: 'Open the product list and view product details.',
  },
  'catalog.cost': {
    label: 'See product costs and stock value',
    description: 'See how much items cost the business and the value of the stock on hand.',
  },
  'catalog.prices': {
    label: 'Change product selling prices',
    description: 'Update the selling prices saved on a product.',
  },
  'catalog.archive': {
    label: 'Hide or restore products',
    description: 'Take an inactive product out of the active list or bring it back.',
  },
  'catalog.print': {
    label: 'Print product labels',
    description: 'Create a printed label for an item.',
  },
  'catalog.share': {
    label: 'Share product labels',
    description: 'Send or export a product label.',
  },
  'media.view': {
    label: 'See saved photos and files',
    description: 'Open the business’s media library and see what has been uploaded.',
  },
  'media.upload': {
    label: 'Upload photos and files',
    description: 'Add photos or other supported files to the media library.',
  },
  'media.delete': {
    label: 'Delete saved photos and files',
    description: 'Remove items from the media library.',
  },
  'media.attach': {
    label: 'Link saved photos and files',
    description: 'Use an item from the media library on a record.',
  },
  'attachments.view': {
    label: 'Open files linked to records',
    description: 'View files already added to a record, such as a copy of a bill.',
  },
  'attachments.upload': {
    label: 'Add files to records',
    description: 'Upload a supporting file, such as a supplier bill, to a record.',
  },
  'contacts.customer_view': {
    label: 'See customer details',
    description: 'Open customer records to find details such as names and phone numbers.',
  },
  'contacts.customer_create': {
    label: 'Add customers',
    description: 'Save a new customer’s details.',
  },
  'contacts.customer_edit': {
    label: 'Edit customer details',
    description: 'Update a saved customer’s details, such as their phone number or address.',
  },
  'contacts.customer_statement': {
    label: 'See customer account history',
    description: 'See a customer’s recorded transactions and balance in one place.',
  },
  'contacts.supplier_view': {
    label: 'See supplier contact details',
    description: 'Look up suppliers in Contacts and open their details.',
  },
  'contacts.supplier_create': {
    label: 'Add supplier contacts',
    description: 'Save a new supplier in Contacts.',
  },
  'contacts.supplier_edit': {
    label: 'Edit supplier contact details',
    description: 'Update a supplier’s details in Contacts.',
  },
  'contacts.supplier_statement': {
    label: 'See supplier account history',
    description: 'See a supplier’s recorded transactions and balance in one place.',
  },
  'audit.view': {
    label: 'See who changed business records',
    description: 'Check the change history to see what was changed, when and by whom.',
  },
  'settings.business': {
    label: 'Edit business details and logo',
    description: 'Update the business profile, including the name and logo.',
  },
  'settings.print': {
    label: 'Change document and print settings',
    description: 'Choose how supported business documents look when printed.',
  },
  'settings.inventory': {
    label: 'Change stock settings',
    description: 'Update the business’s stock settings.',
  },
  'purchases.view': {
    label: 'See purchase records',
    description: 'Open the list of purchases and see the details of each purchase.',
  },
  'purchases.draft': {
    label: 'Prepare purchase records',
    description: 'Enter or edit a purchase while it is still a draft.',
  },
  'purchases.complete': {
    label: 'Confirm purchases',
    description: 'Finish a purchase so the app records the goods received and any amount owed to the supplier.',
  },
  'purchases.cancel': {
    label: 'Cancel purchases',
    description: 'Cancel a saved purchase when the app allows it, for example if it was entered by mistake.',
  },
  'purchases.payment': {
    label: 'Record payments to suppliers',
    description: 'Record money paid to a supplier towards a purchase or outstanding balance.',
  },
  'purchases.notes': {
    label: 'Add notes to purchases',
    description: 'Record extra details on a purchase, such as a supplier’s reference.',
  },
  'purchases.print': {
    label: 'Print purchase documents',
    description: 'Print a document for a saved purchase.',
  },
  'purchases.share': {
    label: 'Share purchase documents',
    description: 'Send or export a document for a saved purchase.',
  },
  'purchases.suppliers_view': {
    label: 'See suppliers in Purchases',
    description: 'Look up suppliers while working in Purchases.',
  },
  'purchases.suppliers_edit': {
    label: 'Add or edit suppliers in Purchases',
    description: 'Add a new supplier or update a saved supplier while working in Purchases.',
  },
  'quotations.view': {
    label: 'See price quotes',
    description: 'Open saved quotations to check the items and prices quoted to customers.',
  },
  'quotations.draft': {
    label: 'Prepare price quotes',
    description: 'Create or edit a quotation before it is ready to give to a customer.',
  },
  'quotations.issue': {
    label: 'Finalise price quotes',
    description: 'Mark a draft quotation as ready to give to a customer.',
  },
  'quotations.status': {
    label: 'Update the status of a quote',
    description: 'Mark what happened to a quotation, such as whether the customer accepted it.',
  },
  'quotations.duplicate': {
    label: 'Copy a price quote',
    description: 'Start a new quotation using the details from an existing one.',
  },
  'quotations.convert': {
    label: 'Start a sale from a quote',
    description: 'Bring the quoted items and prices into the sale screen.',
  },
  'quotations.print': {
    label: 'Print price quotes',
    description: 'Print a copy of a quotation for a customer.',
  },
  'quotations.share': {
    label: 'Share price quotes',
    description: 'Send or export a quotation for a customer.',
  },
  'sales.discount': {
    label: 'Give a discount on a sale',
    description: 'Reduce the amount a customer pays by applying a discount while recording a sale.',
  },
  'sales.price_override': {
    label: 'Change an item’s price for a sale',
    description: 'Use a different price per piece, pack or other unit on the current sale.',
  },
  'sales.notes': {
    label: 'Add notes to sales',
    description: 'Record extra information on a sale, such as a delivery instruction.',
  },
  'sales.print': {
    label: 'Print sales documents',
    description: 'Print a document for a saved sale, such as an invoice.',
  },
  'sales.share': {
    label: 'Share sales documents',
    description: 'Send or export a document for a saved sale, such as an invoice.',
  },
};
