import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612070002_create_fde_dev_tasks',

  async up({ builder }) {
    await builder.createCollection('fdeDevTasks', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('code', { length: 64 }).notNull();
      collection.string('title', { length: 200 }).notNull();
      collection.string('targetDomain', { length: 64 }).notNull();
      collection.text('specSummary').notNull();
      collection.string('repoUrl', { length: 512 }).nullable();
      collection.string('baseBranch', { length: 128 }).notNull();
      collection.string('branchName', { length: 128 }).notNull();
      collection.string('status', { length: 32 }).notNull();
      collection.string('latestRunId', { length: 64 }).nullable();
      collection.string('assignedAgentId', { length: 128 }).nullable();
      collection.text('reportSummary').nullable();
      collection.string('ownerId', { length: 64 }).nullable();
      collection.string('createdById', { length: 64 }).notNull();
      collection.datetime('createdAt').notNull();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_fde_dev_tasks' });
      collection.unique('code', { name: 'uq_fde_dev_tasks_code' });
      collection.unique('branchName', { name: 'uq_fde_dev_tasks_branch' });
      collection.index('targetDomain', { name: 'ix_fde_dev_tasks_domain' });
      collection.index('status', { name: 'ix_fde_dev_tasks_status' });
      collection.index('createdById', { name: 'ix_fde_dev_tasks_creator' });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('fdeDevTasks');
  },
});

export default migration;
