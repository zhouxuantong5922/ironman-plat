import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612090001_ys_unit_configs_and_auto_sync',

  async up({ builder }) {
    await builder.alterCollection('syncYsSettings', (collection) => {
      collection.boolean('autoSyncEnabled').notNull().defaultTo(false);
      collection.integer('defaultIntervalMinutes').notNull().defaultTo(60);
    });

    await builder.createCollection('syncYsUnitConfigs', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.boolean('autoSyncEnabled').notNull();
      collection.integer('intervalMinutes').notNull();
      collection.integer('backfillNextPage').notNull();
      collection.boolean('backfillDone').notNull();
      collection.string('backfillStartedAt', { length: 32 }).nullable();
      collection.integer('remoteTotal').nullable();
      collection.text('visibleColumns').nullable();
      collection.text('extraParams').nullable();
      collection.text('lastRunMessage').nullable();
      collection.datetime('lastRunAt').nullable();
      collection.datetime('nextRunAt').nullable();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_unit_configs' });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('syncYsUnitConfigs');
    await builder.alterCollection('syncYsSettings', (collection) => {
      collection.dropField('autoSyncEnabled');
      collection.dropField('defaultIntervalMinutes');
    });
  },
});

export default migration;
