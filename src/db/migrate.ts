import { db } from './index';
import { users, connectedAccounts, triggers, events } from './schema';

async function migrate() {
  console.log('Running database migrations...');

  try {
    // Create tables
    await db.execute(`
      CREATE TABLE IF NOT EXISTS users (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW() NOT NULL,
        updated_at TIMESTAMP DEFAULT NOW() NOT NULL
      );
    `);

    await db.execute(`
      CREATE TABLE IF NOT EXISTS connected_accounts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id),
        provider TEXT NOT NULL,
        provider_account_id TEXT NOT NULL,
        access_token TEXT NOT NULL,
        refresh_token TEXT,
        token_expires_at TIMESTAMP,
        scope TEXT,
        metadata JSONB,
        created_at TIMESTAMP DEFAULT NOW() NOT NULL,
        updated_at TIMESTAMP DEFAULT NOW() NOT NULL,
        UNIQUE(user_id, provider, provider_account_id)
      );
    `);

    await db.execute(`
      CREATE TABLE IF NOT EXISTS triggers (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL REFERENCES users(id),
        provider TEXT NOT NULL,
        trigger_type TEXT NOT NULL,
        composio_trigger_id TEXT NOT NULL,
        is_active BOOLEAN DEFAULT TRUE NOT NULL,
        config JSONB,
        created_at TIMESTAMP DEFAULT NOW() NOT NULL,
        updated_at TIMESTAMP DEFAULT NOW() NOT NULL
      );
    `);

    await db.execute(`
      CREATE TABLE IF NOT EXISTS events (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        webhook_id TEXT NOT NULL UNIQUE,
        user_id UUID NOT NULL REFERENCES users(id),
        provider TEXT NOT NULL,
        trigger_type TEXT NOT NULL,
        payload JSONB NOT NULL,
        processed BOOLEAN DEFAULT FALSE NOT NULL,
        processed_at TIMESTAMP,
        error TEXT,
        retry_count INTEGER DEFAULT 0 NOT NULL,
        created_at TIMESTAMP DEFAULT NOW() NOT NULL
      );
    `);

    // Create indexes
    await db.execute(`
      CREATE INDEX IF NOT EXISTS idx_events_user_id ON events(user_id);
    `);

    await db.execute(`
      CREATE INDEX IF NOT EXISTS idx_events_provider ON events(provider);
    `);

    await db.execute(`
      CREATE INDEX IF NOT EXISTS idx_events_processed ON events(processed);
    `);

    await db.execute(`
      CREATE INDEX IF NOT EXISTS idx_connected_accounts_user_id ON connected_accounts(user_id);
    `);

    await db.execute(`
      CREATE INDEX IF NOT EXISTS idx_triggers_user_id ON triggers(user_id);
    `);

    console.log('✅ Database migrations completed successfully');

  } catch (error) {
    console.error('❌ Migration failed:', error);
    throw error;
  }
}

// Run migration if called directly
if (require.main === module) {
  migrate()
    .then(() => process.exit(0))
    .catch((error) => {
      console.error(error);
      process.exit(1);
    });
}

export { migrate };
