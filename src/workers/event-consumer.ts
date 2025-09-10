import { Redis } from 'ioredis';
import { db, events, connectedAccounts } from '../db';
import { eq } from 'drizzle-orm';
import { getComposioHelper } from '../lib/composio';

const redis = new Redis(process.env.REDIS_URL!);
const mcpClientUrl = process.env.MCP_CLIENT_URL || 'http://localhost:8000/api/mcp';

interface EventData {
  eventId: string;
  userId: string;
  provider: string;
  triggerType: string;
  payload: string;
}

class EventConsumer {
  private isRunning = false;
  private composio = getComposioHelper();

  async start() {
    if (this.isRunning) {
      console.log('Event consumer is already running');
      return;
    }

    this.isRunning = true;
    console.log('Starting event consumer...');

    // Create consumer group if it doesn't exist
    try {
      await redis.xgroup('CREATE', 'events:incoming', 'event-consumers', '$', 'MKSTREAM');
    } catch (error) {
      // Group might already exist, ignore error
      console.log('Consumer group might already exist');
    }

    // Start consuming events
    this.consumeEvents();
  }

  async stop() {
    this.isRunning = false;
    console.log('Stopping event consumer...');
  }

  private async consumeEvents() {
    while (this.isRunning) {
      try {
        // Read from stream with consumer group
        const messages = await redis.xreadgroup(
          'GROUP', 'event-consumers', 'worker-1',
          'COUNT', 10,
          'BLOCK', 1000,
          'STREAMS', 'events:incoming', '>'
        );

        if (messages && messages.length > 0) {
          const streamMessages = messages[0][1];
          
          for (const [messageId, fields] of streamMessages) {
            await this.processEvent(messageId, fields);
          }
        }
      } catch (error) {
        console.error('Error consuming events:', error);
        await this.sleep(5000); // Wait 5 seconds before retrying
      }
    }
  }

  private async processEvent(messageId: string, fields: string[]) {
    try {
      // Parse event data
      const eventData: EventData = {
        eventId: fields[1],
        userId: fields[3],
        provider: fields[5],
        triggerType: fields[7],
        payload: fields[9],
      };

      console.log(`Processing event: ${eventData.eventId}`);

      // Mark event as processing
      await db
        .update(events)
        .set({ processed: true, processedAt: new Date() })
        .where(eq(events.id, eventData.eventId));

      // Get user's OAuth tokens
      const account = await db
        .select()
        .from(connectedAccounts)
        .where(eq(connectedAccounts.userId, eventData.userId))
        .where(eq(connectedAccounts.provider, eventData.provider))
        .limit(1);

      if (!account.length) {
        throw new Error(`No connected account found for user ${eventData.userId} and provider ${eventData.provider}`);
      }

      // Call MCP client with user context
      const mcpPayload = {
        userId: eventData.userId,
        provider: eventData.provider,
        triggerType: eventData.triggerType,
        payload: JSON.parse(eventData.payload),
        oauthTokens: {
          accessToken: account[0].accessToken,
          refreshToken: account[0].refreshToken,
        },
      };

      // Send to MCP client
      const response = await fetch(`${mcpClientUrl}/process-event`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(mcpPayload),
      });

      if (!response.ok) {
        throw new Error(`MCP client error: ${response.status} ${response.statusText}`);
      }

      const result = await response.json();
      console.log(`Event processed successfully: ${eventData.eventId}`, result);

      // Acknowledge message
      await redis.xack('events:incoming', 'event-consumers', messageId);

    } catch (error) {
      console.error(`Error processing event ${messageId}:`, error);
      
      // Update event with error
      await db
        .update(events)
        .set({ 
          error: error instanceof Error ? error.message : String(error),
          retryCount: db.raw('retry_count + 1'),
        })
        .where(eq(events.id, messageId));

      // TODO: Implement dead letter queue for failed events
      // For now, we'll acknowledge to prevent infinite retries
      await redis.xack('events:incoming', 'event-consumers', messageId);
    }
  }

  private sleep(ms: number): Promise<void> {
    return new Promise(resolve => setTimeout(resolve, ms));
  }
}

// Start the consumer
const consumer = new EventConsumer();

// Handle graceful shutdown
process.on('SIGINT', async () => {
  console.log('Received SIGINT, shutting down gracefully...');
  await consumer.stop();
  await redis.quit();
  process.exit(0);
});

process.on('SIGTERM', async () => {
  console.log('Received SIGTERM, shutting down gracefully...');
  await consumer.stop();
  await redis.quit();
  process.exit(0);
});

// Start consuming
consumer.start().catch(console.error);
