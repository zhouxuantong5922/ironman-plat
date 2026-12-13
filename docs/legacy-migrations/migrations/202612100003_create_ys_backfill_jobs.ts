import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612100003_create_ys_backfill_jobs',

  async up({ builder }) {
    // 持久化 YS 后台持续回填任务运行态与心跳租约，服务重启可识别中断任务并断点续跑
    await builder.createCollection('syncYsBackfillJobs', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('status', { length: 32 }).notNull();
      collection.string('mode', { length: 32 }).notNull();
      collection.string('scope', { length: 32 }).notNull();
      collection.integer('round').notNull().defaultTo(0);
      collection.integer('pagesPerCycle').notNull().defaultTo(5);
      collection.string('currentUnitKey', { length: 64 }).nullable();
      collection.string('currentUnitTitle', { length: 128 }).nullable();
      collection.integer('totalFetched').notNull().defaultTo(0);
      collection.integer('totalInserted').notNull().defaultTo(0);
      collection.integer('totalUpdated').notNull().defaultTo(0);
      collection.integer('totalSkippedRows').notNull().defaultTo(0);
      collection.text('message').notNull();
      collection.text('snapshotJson').notNull();
      collection.datetime('heartbeatAt').notNull();
      collection.datetime('startedAt').notNull();
      collection.datetime('finishedAt').nullable();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_backfill_jobs' });
      collection.index(['status', 'updatedAt'], {
        name: 'idx_sync_ys_backfill_jobs_status_updated',
      });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('syncYsBackfillJobs');
  },
});

export default migration;
