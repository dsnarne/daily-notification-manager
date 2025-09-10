import request from 'supertest';
import crypto from 'crypto';
import app from '../index';

const webhookSecret = 'test-webhook-secret';
process.env.COMPOSIO_WEBHOOK_SECRET = webhookSecret;

function generateSignature(payload: string, secret: string): string {
  return crypto
    .createHmac('sha256', secret)
    .update(payload)
    .digest('hex');
}

describe('Composio Webhook Tests', () => {
  describe('POST /composio/triggers', () => {
    it('should verify HMAC signature and process webhook', async () => {
      const payload = {
        userId: 'test-user-id',
        provider: 'gmail',
        triggerType: 'email_received',
        data: {
          messageId: 'msg123',
          subject: 'Test Email',
          from: 'test@example.com',
        },
      };

      const signature = generateSignature(JSON.stringify(payload), webhookSecret);

      const response = await request(app)
        .post('/composio/triggers')
        .set('x-composio-signature', signature)
        .set('x-composio-webhook-id', 'webhook-123')
        .send(payload)
        .expect(200);

      expect(response.body.message).toBe('Event received and enqueued');
      expect(response.body.eventId).toBeDefined();
    });

    it('should reject webhook with invalid signature', async () => {
      const payload = {
        userId: 'test-user-id',
        provider: 'gmail',
        triggerType: 'email_received',
        data: { messageId: 'msg123' },
      };

      const response = await request(app)
        .post('/composio/triggers')
        .set('x-composio-signature', 'invalid-signature')
        .set('x-composio-webhook-id', 'webhook-123')
        .send(payload)
        .expect(401);

      expect(response.body.error).toBe('Invalid signature');
    });

    it('should reject webhook without required headers', async () => {
      const payload = {
        userId: 'test-user-id',
        provider: 'gmail',
        triggerType: 'email_received',
      };

      const response = await request(app)
        .post('/composio/triggers')
        .send(payload)
        .expect(400);

      expect(response.body.error).toBe('Missing required headers');
    });

    it('should handle duplicate webhook-id (idempotency)', async () => {
      const payload = {
        userId: 'test-user-id',
        provider: 'gmail',
        triggerType: 'email_received',
        data: { messageId: 'msg123' },
      };

      const signature = generateSignature(JSON.stringify(payload), webhookSecret);
      const webhookId = 'duplicate-webhook-123';

      // First request
      await request(app)
        .post('/composio/triggers')
        .set('x-composio-signature', signature)
        .set('x-composio-webhook-id', webhookId)
        .send(payload)
        .expect(200);

      // Second request with same webhook-id
      const response = await request(app)
        .post('/composio/triggers')
        .set('x-composio-signature', signature)
        .set('x-composio-webhook-id', webhookId)
        .send(payload)
        .expect(200);

      expect(response.body.message).toBe('Event already processed');
    });

    it('should reject webhook with missing required fields', async () => {
      const payload = {
        provider: 'gmail',
        triggerType: 'email_received',
      };

      const signature = generateSignature(JSON.stringify(payload), webhookSecret);

      const response = await request(app)
        .post('/composio/triggers')
        .set('x-composio-signature', signature)
        .set('x-composio-webhook-id', 'webhook-123')
        .send(payload)
        .expect(400);

      expect(response.body.error).toBe('Missing required fields');
    });
  });

  describe('POST /admin/composio/subscribe', () => {
    it('should create trigger subscription', async () => {
      const payload = {
        userId: 'test-user-id',
        provider: 'gmail',
        triggerType: 'email_received',
        config: {
          labelIds: ['INBOX'],
          maxResults: 10,
        },
      };

      // Mock the Composio SDK
      const mockCreateTriggerSubscription = jest.fn().mockResolvedValue({
        id: 'trigger-123',
        status: 'active',
      });

      jest.doMock('../lib/composio', () => ({
        getComposioHelper: () => ({
          createTriggerSubscription: mockCreateTriggerSubscription,
        }),
      }));

      const response = await request(app)
        .post('/admin/composio/subscribe')
        .send(payload)
        .expect(201);

      expect(response.body.message).toBe('Trigger subscription created');
      expect(response.body.trigger).toBeDefined();
      expect(response.body.subscription).toBeDefined();
    });

    it('should reject subscription with missing fields', async () => {
      const payload = {
        provider: 'gmail',
        triggerType: 'email_received',
      };

      const response = await request(app)
        .post('/admin/composio/subscribe')
        .send(payload)
        .expect(400);

      expect(response.body.error).toBe('Missing required fields');
    });
  });
});
