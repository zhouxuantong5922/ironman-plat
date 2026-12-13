import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612070001_create_sync_ys_tables',

  async up({ builder }) {
    await builder.createCollection('syncYsWatermarks', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('domain', { length: 64 }).notNull();
      collection.string('domainTitle', { length: 128 }).notNull();
      collection.string('syncMode', { length: 32 }).notNull();
      collection.string('cursor', { length: 128 }).nullable();
      collection.datetime('lastSyncedAt').nullable();
      collection.string('status', { length: 32 }).notNull();
      collection.integer('recordCount').notNull();
      collection.text('lastError').nullable();
      collection.datetime('createdAt').notNull();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_watermarks' });
      collection.unique('domain', { name: 'uq_sync_ys_watermarks_domain' });
    });

    await builder.createCollection('syncYsLogs', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('batchNo', { length: 64 }).notNull();
      collection.string('domain', { length: 64 }).notNull();
      collection.string('mode', { length: 32 }).notNull();
      collection.string('idempotencyKey', { length: 128 }).notNull();
      collection.integer('recordCount').notNull();
      collection.integer('durationMs').notNull();
      collection.string('status', { length: 32 }).notNull();
      collection.text('message').nullable();
      collection.string('operatorId', { length: 64 }).nullable();
      collection.datetime('createdAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_logs' });
      collection.unique('batchNo', { name: 'uq_sync_ys_logs_batch_no' });
      collection.unique('idempotencyKey', { name: 'uq_sync_ys_logs_idem' });
      collection.index('domain', { name: 'ix_sync_ys_logs_domain' });
      collection.index('createdAt', { name: 'ix_sync_ys_logs_created_at' });
    });

    await builder.createCollection('syncYsSalesContracts', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('contractNo', { length: 64 }).notNull();
      collection.string('projectCode', { length: 64 }).notNull();
      collection.string('customerName', { length: 200 }).notNull();
      collection.string('title', { length: 255 }).notNull();
      collection.decimal('totalAmount', { precision: 18, scale: 2 }).notNull();
      collection.decimal('invoicedAmount', { precision: 18, scale: 2 }).notNull();
      collection.decimal('receivedAmount', { precision: 18, scale: 2 }).notNull();
      collection.datetime('nextReceivableDate').nullable();
      collection.string('ownerName', { length: 100 }).nullable();
      collection.string('riskLevel', { length: 32 }).notNull();
      collection.datetime('syncedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_sales_contracts' });
      collection.unique('contractNo', { name: 'uq_sync_ys_sales_contract_no' });
      collection.index('projectCode', { name: 'ix_sync_ys_sales_project_code' });
    });

    await builder.createCollection('syncYsPurchaseOrders', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('orderNo', { length: 64 }).notNull();
      collection.string('projectCode', { length: 64 }).notNull();
      collection.string('supplierName', { length: 200 }).notNull();
      collection.string('materialSummary', { length: 255 }).notNull();
      collection.decimal('orderAmount', { precision: 18, scale: 2 }).notNull();
      collection
        .decimal('historicalAvgAmount', { precision: 18, scale: 2 })
        .nullable();
      collection.decimal('budgetLimit', { precision: 18, scale: 2 }).nullable();
      collection.decimal('paidAmount', { precision: 18, scale: 2 }).notNull();
      collection.datetime('expectedDeliveryDate').nullable();
      collection.boolean('overBudgetFlag').notNull();
      collection.datetime('syncedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_purchase_orders' });
      collection.unique('orderNo', { name: 'uq_sync_ys_po_order_no' });
      collection.index('projectCode', { name: 'ix_sync_ys_po_project_code' });
    });

    await builder.createCollection('syncYsCostLedgers', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('ledgerNo', { length: 64 }).notNull();
      collection.string('projectCode', { length: 64 }).notNull();
      collection.string('contractNo', { length: 64 }).nullable();
      collection.string('costType', { length: 32 }).notNull();
      collection.string('period', { length: 32 }).notNull();
      collection.decimal('amount', { precision: 18, scale: 2 }).notNull();
      collection.decimal('hours', { precision: 10, scale: 2 }).nullable();
      collection.string('description', { length: 255 }).nullable();
      collection.datetime('syncedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_cost_ledgers' });
      collection.unique('ledgerNo', { name: 'uq_sync_ys_cost_ledger_no' });
      collection.index('projectCode', { name: 'ix_sync_ys_cost_project_code' });
      collection.index('costType', { name: 'ix_sync_ys_cost_type' });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('syncYsCostLedgers');
    await builder.dropCollection('syncYsPurchaseOrders');
    await builder.dropCollection('syncYsSalesContracts');
    await builder.dropCollection('syncYsLogs');
    await builder.dropCollection('syncYsWatermarks');
  },
});

export default migration;
