import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612130001_create_cockpit_receivables',

  async up({ builder }) {
    await builder.createCollection('cockpitArLedgers', (collection) => {
      collection.string('id', { length: 160 }).notNull();
      collection.string('arDocCode', { length: 64 }).notNull();
      collection.string('orderNo', { length: 64 }).nullable();
      collection.string('invoiceNo', { length: 64 }).nullable();
      collection.string('projectCode', { length: 64 }).nullable();
      collection.string('projectName', { length: 255 }).nullable();
      collection.string('customerCode', { length: 64 }).nullable();
      collection.string('customerName', { length: 255 }).notNull();
      collection.string('customerContact', { length: 64 }).nullable();
      collection.string('customerPhone', { length: 32 }).nullable();
      collection.string('customerEmail', { length: 128 }).nullable();
      collection.string('salesDept', { length: 128 }).nullable();
      collection.string('salesPerson', { length: 64 }).nullable();
      collection.string('assigneeUserId', { length: 64 }).nullable();
      collection.string('stageLabel', { length: 64 }).nullable();
      collection.string('dueDate', { length: 16 }).notNull();
      collection.integer('overdueDays').notNull().defaultTo(0);

      collection.float('contractAmt').notNull().defaultTo(0);
      collection.float('invoicedAmt').notNull().defaultTo(0);
      collection.float('receivedAmt').notNull().defaultTo(0);
      collection.float('unpaidAmt').notNull().defaultTo(0);
      collection.string('riskPool', { length: 32 }).notNull();

      collection.boolean('isWarranty').notNull().defaultTo(false);
      collection.boolean('isDisputed').notNull().defaultTo(false);
      collection.string('promisedDate', { length: 16 }).nullable();
      collection.integer('remindCount').notNull().defaultTo(0);
      collection.datetime('lastRemindedAt').nullable();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_cockpit_ar_ledgers' });
      collection.unique(['arDocCode'], { name: 'uq_cockpit_ar_doc_code' });
      collection.index(['riskPool'], { name: 'idx_cockpit_ar_risk_pool' });
      collection.index(['salesPerson'], { name: 'idx_cockpit_ar_sales_person' });
      collection.index(['dueDate'], { name: 'idx_cockpit_ar_due_date' });
    });

    await builder.createCollection('cockpitArActions', (collection) => {
      collection.string('id', { length: 160 }).notNull();
      collection.string('ledgerId', { length: 160 }).notNull();
      collection.string('arDocCode', { length: 64 }).notNull();
      collection.string('actionType', { length: 32 }).notNull();
      collection.string('promisedDate', { length: 16 }).nullable();
      collection.text('note').nullable();
      collection.string('operatorId', { length: 64 }).nullable();
      collection.string('operatorName', { length: 64 }).nullable();
      collection.datetime('createdAt').notNull();

      collection.primary('id', { name: 'pk_cockpit_ar_actions' });
      collection.index(['ledgerId'], { name: 'idx_cockpit_ar_actions_ledger' });
      collection.index(['arDocCode'], { name: 'idx_cockpit_ar_actions_doc' });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('cockpitArActions');
    await builder.dropCollection('cockpitArLedgers');
  },
});

export default migration;
