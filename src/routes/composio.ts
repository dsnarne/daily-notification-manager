import { Router, Request, Response } from 'express';
import crypto from 'crypto';
import { db, events, users, triggers } from '../db';
import { eq } from 'drizzle-orm';
import { Redis } from 'ioredis';

const router = Router();
const redis = new Redis(process.env.REDIS_URL!);

/**
 * Verify HMAC signature from Composio webhook
 */
function verifyWebhookSignature(payload: string, signature: string, secret: string): boolean {
  const expectedSignature = crypto
    .createHmac('sha256', secret)
    .update(payload)
    .digest('hex');
  
  return crypto.timingSafeEqual(
    Buffer.from(signature, 'hex'),
    Buffer.from(expectedSignature, 'hex')
  );
}

/**
 * POST /composio/triggers
 * Handles incoming webhooks from Composio
 */
router.post('/triggers', async (req: Request, res: Response) => {
  try {
    const signature = req.headers['x-composio-signature'] as string;
    const webhookId = req.headers['x-composio-webhook-id'] as string;
    const webhookSecret = process.env.COMPOSIO_WEBHOOK_SECRET;

    if (!webhookSecret) {
      console.error('COMPOSIO_WEBHOOK_SECRET not configured');
      return res.status(500).json({ error: 'Webhook secret not configured' });
    }

    if (!signature || !webhookId) {
      return res.status(400).json({ error: 'Missing required headers' });
    }

    // Verify HMAC signature
    const payload = JSON.stringify(req.body);
    if (!verifyWebhookSignature(payload, signature, webhookSecret)) {
      console.error('Invalid webhook signature');
      return res.status(401).json({ error: 'Invalid signature' });
    }

    // Extract user information from webhook payload
    const { userId, provider, triggerType, data } = req.body;

    if (!userId || !provider || !triggerType) {
      return res.status(400).json({ error: 'Missing required fields' });
    }

    // Check if webhook-id already exists (idempotency)
    const existingEvent = await db
      .select()
      .from(events)
      .where(eq(events.webhookId, webhookId))
      .limit(1);

    if (existingEvent.length > 0) {
      console.log(`Duplicate webhook received: ${webhookId}`);
      return res.status(200).json({ message: 'Event already processed' });
    }

    // Verify user exists
    const user = await db
      .select()
      .from(users)
      .where(eq(users.id, userId))
      .limit(1);

    if (!user.length) {
      console.error(`User not found: ${userId}`);
      return res.status(404).json({ error: 'User not found' });
    }

    // Store event in database
    const event = await db
      .insert(events)
      .values({
        webhookId,
        userId,
        provider,
        triggerType,
        payload: data || req.body,
      })
      .returning();

    // Enqueue event to Redis stream
    await redis.xadd(
      'events:incoming',
      '*',
      'eventId', event[0].id,
      'userId', userId,
      'provider', provider,
      'triggerType', triggerType,
      'payload', JSON.stringify(data || req.body)
    );

    console.log(`Event enqueued: ${event[0].id}`);

    // Return 200 immediately (webhook requirement)
    res.status(200).json({ 
      message: 'Event received and enqueued',
      eventId: event[0].id 
    });

  } catch (error) {
    console.error('Error processing webhook:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

/**
 * POST /admin/composio/subscribe
 * Create trigger subscription for a user
 */
router.post('/subscribe', async (req: Request, res: Response) => {
  try {
    const { userId, provider, triggerType, config } = req.body;

    if (!userId || !provider || !triggerType) {
      return res.status(400).json({ error: 'Missing required fields' });
    }

    // Verify user exists
    const user = await db
      .select()
      .from(users)
      .where(eq(users.id, userId))
      .limit(1);

    if (!user.length) {
      return res.status(404).json({ error: 'User not found' });
    }

    // Create trigger subscription via Composio
    const { getComposioHelper } = await import('../lib/composio');
    const composio = getComposioHelper();
    
    const subscription = await composio.createTriggerSubscription({
      userId,
      provider,
      triggerType,
      config,
    });

    // Store trigger in database
    const trigger = await db
      .insert(triggers)
      .values({
        userId,
        provider,
        triggerType,
        composioTriggerId: subscription.id,
        config,
      })
      .returning();

    res.status(201).json({
      message: 'Trigger subscription created',
      trigger: trigger[0],
      subscription,
    });

  } catch (error) {
    console.error('Error creating trigger subscription:', error);
    res.status(500).json({ error: 'Internal server error' });
  }
});

export default router;
