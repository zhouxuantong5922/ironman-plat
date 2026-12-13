import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612100001_create_mrp_margin_tables',

  async up({ builder }) {
    // 1. 物料 MRP 策略与专用件呆滞折算扩展表
    await builder.createCollection('mrpMaterialPolicies', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('materialCode', { length: 128 }).notNull();
      collection.string('materialName', { length: 255 }).nullable();
      collection.boolean('isDedicated').notNull().defaultTo(false);
      collection.float('moq').notNull().defaultTo(1);
      collection.float('mpq').notNull().defaultTo(1);
      collection.float('safetyStock').notNull().defaultTo(0);
      collection.integer('leadTimeDays').notNull().defaultTo(7);
      collection.float('defaultUnitPrice').notNull().defaultTo(0);
      collection.float('obsolescenceRate').notNull().defaultTo(1);
      collection.text('notes').nullable();
      collection.string('updatedBy', { length: 128 }).nullable();
      collection.datetime('createdAt').notNull();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_mrp_material_policies' });
      collection.unique(['materialCode'], {
        name: 'uq_mrp_material_policies_code',
      });
    });

    // 2. 本地工程/订单 BOM 快照与版本对比表（支持 ETO 报价草稿导入 + YS BOM 版本冻结）
    await builder.createCollection('mrpBomSnapshots', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('snapshotCode', { length: 128 }).notNull();
      collection.string('projectCode', { length: 128 }).nullable();
      collection.string('salesOrderCode', { length: 128 }).nullable();
      collection.string('parentMaterialCode', { length: 128 }).notNull();
      collection.string('parentMaterialName', { length: 255 }).nullable();
      collection.string('versionLabel', { length: 64 }).notNull();
      collection.string('sourceType', { length: 32 }).notNull();
      collection.text('linesJson').notNull();
      collection.integer('lineCount').notNull().defaultTo(0);
      collection.float('totalEstimatedCost').notNull().defaultTo(0);
      collection.text('notes').nullable();
      collection.string('createdBy', { length: 128 }).nullable();
      collection.datetime('createdAt').notNull();

      collection.primary('id', { name: 'pk_mrp_bom_snapshots' });
      collection.unique(['snapshotCode'], {
        name: 'uq_mrp_bom_snapshots_code',
      });
      collection.index(['parentMaterialCode'], {
        name: 'idx_mrp_bom_snapshots_parent',
      });
      collection.index(['projectCode'], {
        name: 'idx_mrp_bom_snapshots_project',
      });
    });

    // 3. 平台软预留锁库池（防止“一料多占”）
    await builder.createCollection('mrpSoftReservations', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('reservationCode', { length: 128 }).notNull();
      collection.string('projectCode', { length: 128 }).nullable();
      collection.string('salesOrderCode', { length: 128 }).nullable();
      collection.string('materialCode', { length: 128 }).notNull();
      collection.string('materialName', { length: 255 }).nullable();
      collection.float('reservedQty').notNull().defaultTo(0);
      collection.integer('priority').notNull().defaultTo(100);
      collection.string('status', { length: 24 }).notNull().defaultTo('active');
      collection.text('notes').nullable();
      collection.string('createdBy', { length: 128 }).nullable();
      collection.datetime('createdAt').notNull();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_mrp_soft_reservations' });
      collection.unique(['reservationCode'], {
        name: 'uq_mrp_soft_reservations_code',
      });
      collection.index(['materialCode', 'status'], {
        name: 'idx_mrp_soft_res_mat_status',
      });
    });

    // 4. MRP 净需求模拟与三阶段毛利率测算批次记录表
    await builder.createCollection('mrpSimulationRuns', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('runCode', { length: 128 }).notNull();
      collection.string('title', { length: 255 }).notNull();
      collection.string('demandScope', { length: 32 }).notNull();
      collection.string('targetCode', { length: 128 }).nullable();
      collection.float('marginRedlinePct').notNull().defaultTo(18);
      collection.float('laborOverheadPct').notNull().defaultTo(8);
      collection.float('freightAmount').notNull().defaultTo(0);
      collection.integer('totalDemandLines').notNull().defaultTo(0);
      collection.integer('shortageItemsCount').notNull().defaultTo(0);
      collection.float('totalPurchaseAmount').notNull().defaultTo(0);
      collection.float('totalObsolescenceCost').notNull().defaultTo(0);
      collection.float('stage1MarginPct').nullable();
      collection.float('stage2BookMarginPct').nullable();
      collection.float('stage2RiskMarginPct').nullable();
      collection.float('stage3ActualMarginPct').nullable();
      collection.text('summaryJson').notNull();
      collection.text('purchaseSuggestionsJson').notNull();
      collection.text('marginBreakdownJson').notNull();
      collection.string('createdBy', { length: 128 }).nullable();
      collection.datetime('createdAt').notNull();

      collection.primary('id', { name: 'pk_mrp_simulation_runs' });
      collection.unique(['runCode'], {
        name: 'uq_mrp_simulation_runs_code',
      });
      collection.index(['createdAt'], {
        name: 'idx_mrp_simulation_runs_created',
      });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('mrpSimulationRuns');
    await builder.dropCollection('mrpSoftReservations');
    await builder.dropCollection('mrpBomSnapshots');
    await builder.dropCollection('mrpMaterialPolicies');
  },
});

export default migration;
