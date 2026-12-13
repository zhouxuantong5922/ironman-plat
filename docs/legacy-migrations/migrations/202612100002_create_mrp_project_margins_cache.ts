import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612100002_create_mrp_project_margins_cache',

  async up({ builder }) {
    // 预汇聚项目/订单三阶段毛利与主档溯源缓存表（后台自动汇聚，前端毫秒级加载）
    await builder.createCollection('mrpProjectMargins', (collection) => {
      collection.string('id', { length: 160 }).notNull();
      collection.string('targetKey', { length: 160 }).notNull();
      collection.string('projectCode', { length: 128 }).nullable();
      collection.string('projectName', { length: 255 }).nullable();
      collection.boolean('inMasterProject').notNull().defaultTo(false);
      collection.boolean('hasSalesOrder').notNull().defaultTo(false);
      collection.boolean('hasBom').notNull().defaultTo(false);
      collection.boolean('hasMaterialOut').notNull().defaultTo(false);
      collection.boolean('isObsolete').notNull().defaultTo(false);
      collection.boolean('isArchived').notNull().defaultTo(false);
      collection.datetime('archivedAt').nullable();
      collection.string('archiveNote', { length: 255 }).nullable();
      collection.string('projectStatus', { length: 32 }).notNull();
      collection.string('customerName', { length: 255 }).nullable();
      collection.text('salesOrderCodesJson').notNull();
      collection.string('earliestOrderDate', { length: 32 }).nullable();
      collection.string('latestOrderDate', { length: 32 }).nullable();
      collection.float('deliveryProgressPct').notNull().defaultTo(0);
      collection.integer('orderLineCount').notNull().defaultTo(0);
      collection.integer('bomLineCount').notNull().defaultTo(0);
      collection.float('revenueWithTax').notNull().defaultTo(0);
      collection.float('revenueExTax').notNull().defaultTo(0);
      collection.float('stage1MatCost').notNull().defaultTo(0);
      collection.string('stage1Source', { length: 24 }).notNull();
      collection.float('stage2BookMatCost').notNull().defaultTo(0);
      collection.float('stage2ObsCost').notNull().defaultTo(0);
      collection.float('stage3ActualMatCost').notNull().defaultTo(0);
      collection.float('stage3SubcontractCost').notNull().defaultTo(0);
      collection.datetime('computedAt').notNull();

      collection.primary('id', { name: 'pk_mrp_project_margins' });
      collection.unique(['targetKey'], {
        name: 'uq_mrp_project_margins_target',
      });
      collection.index(['projectStatus', 'isArchived'], {
        name: 'idx_mrp_prj_margins_status_arch',
      });
      collection.index(['latestOrderDate'], {
        name: 'idx_mrp_prj_margins_date',
      });
      collection.index(['hasBom'], {
        name: 'idx_mrp_prj_margins_bom',
      });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('mrpProjectMargins');
  },
});

export default migration;
