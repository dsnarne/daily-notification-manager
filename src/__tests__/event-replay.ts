import request from 'supertest';
import crypto from 'crypto';
import fs from 'fs';
import path from 'path';
import app from '../index';

const webhookSecret = 'test-webhook-secret';
process.env.COMPOSIO_WEBHOOK_SECRET = webhookSecret;

function generateSignature(payload: string, secret: string): string {
  return crypto
    .createHmac('sha256', secret)
    .update(payload)
    .digest('hex');
}

/**
 * Event replay script for testing with sample Composio events
 */
async function replayEvent(eventFile: string) {
  try {
    // Load event fixture
    const eventPath = path.join(__dirname, '..', '..', 'fixtures', eventFile);
    const eventData = JSON.parse(fs.readFileSync(eventPath, 'utf8'));

    console.log(`Replaying event from ${eventFile}:`, eventData);

    // Generate signature
    const payload = JSON.stringify(eventData);
    const signature = generateSignature(payload, webhookSecret);

    // Send webhook
    const response = await request(app)
      .post('/composio/triggers')
      .set('x-composio-signature', signature)
      .set('x-composio-webhook-id', `replay-${Date.now()}`)
      .send(eventData);

    console.log('Response status:', response.status);
    console.log('Response body:', response.body);

    if (response.status === 200) {
      console.log('✅ Event replayed successfully');
    } else {
      console.log('❌ Event replay failed');
    }

  } catch (error) {
    console.error('Error replaying event:', error);
  }
}

// Run event replay if called directly
if (require.main === module) {
  const eventFile = process.argv[2] || 'composio_event.json';
  replayEvent(eventFile);
}

export { replayEvent };
