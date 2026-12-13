import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612120001_create_cockpit_order_gross_margins',

  async up({ builder }) {
    // 订单行级全链路三阶段毛利分析宽表（对标 YonSuite 全链路毛利方案）
    await builder.createCollection('cockpitOrderGrossMargins', (collection) => {
      collection.string('id', { length: 160 }).notNull();
      collection.string('orderNo', { length: 64 }).notNull();
      collection.string('orderLineId', { length: 96 }).notNull();
      collection.string('projectCode', { length: 64 }).nullable();
      collection.string('projectName', { length: 255 }).nullable();
      collection.string('salesType', { length: 64 }).notNull();
      collection.string('salesDept', { length: 128 }).nullable();
      collection.string('salesPerson', { length: 64 }).nullable();
      collection.string('customerCode', { length: 64 }).nullable();
      collection.string('customerName', { length: 255 }).nullable();
      collection.string('materialCode', { length: 64 }).notNull();
      collection.string('materialName', { length: 255 }).nullable();
      collection.string('orderDate', { length: 16 }).notNull();
      collection.string('acctPeriod', { length: 16 }).nullable();
      collection.string('orderStatus', { length: 32 }).notNull();
      collection.boolean('isClosedPeriod').notNull().defaultTo(false);
      collection.boolean('hasBom').notNull().defaultTo(false);
      collection.string('costBasis', { length: 32 }).notNull();

      // 数量与收入（折算 CNY 不含税口径）
      collection.float('orderQty').notNull().defaultTo(0);
      collection.float('deliveredQty').notNull().defaultTo(0);
      collection.string('origCurrency', { length: 16 }).notNull().defaultTo('CNY');
      collection.float('exchangeRate').notNull().defaultTo(1);
      collection.float('orderExclTaxAmt').notNull().defaultTo(0);
      collection.float('realizedExclTaxAmt').notNull().defaultTo(0);

      // 三阶段成本（CNY 不含税）
      collection.float('estBomMatCost').notNull().defaultTo(0);
      collection.float('dynMrpMatCost').notNull().defaultTo(0);
      collection.float('moqIdleRiskCost').notNull().defaultTo(0);
      collection.float('actMatCost').notNull().defaultTo(0);
      collection.float('actLaborMfgCost').notNull().defaultTo(0);
      collection.float('actOutsourceFee').notNull().defaultTo(0);
      collection.float('actProjectDirectFee').notNull().defaultTo(0);
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_cockpit_order_gross_margins' });
      collection.unique(['orderNo', 'orderLineId'], {
        name: 'uq_cockpit_gm_order_line',
      });
      collection.index(['orderDate'], { name: 'idx_cockpit_gm_order_date' });
      collection.index(['acctPeriod'], { name: 'idx_cockpit_gm_acct_period' });
      collection.index(['projectCode'], { name: 'idx_cockpit_gm_project_code' });
      collection.index(['salesType'], { name: 'idx_cockpit_gm_sales_type' });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('cockpitOrderGrossMargins');
  },
});

export default migration;
