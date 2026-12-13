import { defineMigration, type MigrationDefinition } from '@nocobase/db';

const migration: MigrationDefinition = defineMigration({
  name: '202612080001_upgrade_ys_sync_hub',

  async up({ builder }) {
    await builder.createCollection('syncYsSettings', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.boolean('devOpenApiEnabled').notNull();
      collection.string('syncSource', { length: 32 }).notNull();
      collection.integer('qpsLimit').notNull();
      collection.integer('maxPagesPerRun').notNull();
      collection.integer('pageSize').notNull();
      collection.boolean('autoNotifyOnAnomaly').notNull();
      collection.string('updatedBy', { length: 64 }).nullable();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_settings' });
    });

    await builder.createCollection('syncYsRecords', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('domainGroup', { length: 32 }).notNull();
      collection.string('unitKey', { length: 64 }).notNull();
      collection.string('rowUid', { length: 160 }).notNull();
      collection.string('docId', { length: 128 }).nullable();
      collection.string('lineId', { length: 128 }).nullable();
      collection.string('docCode', { length: 128 }).notNull();
      collection.string('docDate', { length: 32 }).nullable();
      collection.string('pubts', { length: 32 }).nullable();
      collection.string('status', { length: 64 }).nullable();
      collection.string('orgName', { length: 200 }).nullable();
      collection.string('partnerName', { length: 200 }).nullable();
      collection.string('projectCode', { length: 128 }).nullable();
      collection.string('ownerName', { length: 100 }).nullable();
      collection.string('materialCode', { length: 128 }).nullable();
      collection.string('materialName', { length: 255 }).nullable();
      collection.decimal('qty', { precision: 18, scale: 4 }).notNull();
      collection.decimal('amount', { precision: 18, scale: 2 }).notNull();
      collection.boolean('isMock').notNull();
      collection.text('rawPayload').nullable();
      collection.datetime('syncedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_records' });
      collection.unique(['unitKey', 'rowUid'], {
        name: 'uq_sync_ys_records_unit_uid',
      });
      collection.index(['unitKey', 'pubts'], {
        name: 'ix_sync_ys_records_unit_pubts',
      });
      collection.index(['unitKey', 'projectCode'], {
        name: 'ix_sync_ys_records_unit_prj',
      });
      collection.index(['domainGroup', 'docCode'], {
        name: 'ix_sync_ys_records_grp_code',
      });
    });

    await builder.createCollection('syncYsOrgMembers', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('ysMemberKey', { length: 128 }).notNull();
      collection.string('staffCode', { length: 64 }).nullable();
      collection.string('name', { length: 100 }).notNull();
      collection.string('deptName', { length: 160 }).nullable();
      collection.string('orgName', { length: 200 }).nullable();
      collection.string('email', { length: 160 }).nullable();
      collection.string('mobile', { length: 64 }).nullable();
      collection.text('ysRoleNames').nullable();
      collection.string('businessRole', { length: 32 }).notNull();
      collection.string('nocobaseUserId', { length: 64 }).nullable();
      collection.string('nocobaseUserName', { length: 128 }).nullable();
      collection.boolean('notifyEnabled').notNull();
      collection.boolean('isMock').notNull();
      collection.datetime('syncedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_org_members' });
      collection.unique('ysMemberKey', {
        name: 'uq_sync_ys_org_member_key',
      });
      collection.index('businessRole', {
        name: 'ix_sync_ys_org_business_role',
      });
      collection.index('name', {
        name: 'ix_sync_ys_org_member_name',
      });
    });

    await builder.createCollection('syncYsAnomalies', (collection) => {
      collection.string('id', { length: 64 }).notNull();
      collection.string('fingerprint', { length: 190 }).notNull();
      collection.string('ruleCode', { length: 64 }).notNull();
      collection.string('severity', { length: 16 }).notNull();
      collection.string('domainGroup', { length: 32 }).notNull();
      collection.string('unitKey', { length: 64 }).notNull();
      collection.string('unitTitle', { length: 128 }).notNull();
      collection.string('docCode', { length: 128 }).nullable();
      collection.string('projectCode', { length: 128 }).nullable();
      collection.string('title', { length: 255 }).notNull();
      collection.text('detail').notNull();
      collection.text('upstreamImpact').notNull();
      collection.text('downstreamImpact').notNull();
      collection.string('ownerRole', { length: 32 }).notNull();
      collection.string('ownerName', { length: 100 }).nullable();
      collection.string('assigneeUserId', { length: 64 }).nullable();
      collection.string('assigneeUserName', { length: 128 }).nullable();
      collection.string('notificationStatus', { length: 32 }).notNull();
      collection.datetime('notifiedAt').nullable();
      collection.string('status', { length: 32 }).notNull();
      collection.datetime('detectedAt').notNull();
      collection.datetime('updatedAt').notNull();

      collection.primary('id', { name: 'pk_sync_ys_anomalies' });
      collection.unique('fingerprint', {
        name: 'uq_sync_ys_anomalies_fp',
      });
      collection.index(['status', 'severity'], {
        name: 'ix_sync_ys_anomalies_status_sev',
      });
      collection.index('unitKey', {
        name: 'ix_sync_ys_anomalies_unit',
      });
      collection.index('projectCode', {
        name: 'ix_sync_ys_anomalies_prj',
      });
    });
  },

  async down({ builder }) {
    await builder.dropCollection('syncYsAnomalies');
    await builder.dropCollection('syncYsOrgMembers');
    await builder.dropCollection('syncYsRecords');
    await builder.dropCollection('syncYsSettings');
  },
});

export default migration;
