import { db } from '../db';
import { users, connectedAccounts, events, triggers } from '../db/schema';

// Mock database for tests
jest.mock('../db', () => ({
  db: {
    select: jest.fn().mockReturnThis(),
    from: jest.fn().mockReturnThis(),
    where: jest.fn().mockReturnThis(),
    limit: jest.fn().mockReturnThis(),
    insert: jest.fn().mockReturnThis(),
    values: jest.fn().mockReturnThis(),
    returning: jest.fn().mockResolvedValue([{ id: 'test-event-id' }]),
    update: jest.fn().mockReturnThis(),
    set: jest.fn().mockReturnThis(),
    raw: jest.fn().mockReturnValue('retry_count + 1'),
  },
}));

// Mock Redis
jest.mock('ioredis', () => {
  return jest.fn().mockImplementation(() => ({
    xadd: jest.fn().mockResolvedValue('1234567890-0'),
    xreadgroup: jest.fn().mockResolvedValue(null),
    xack: jest.fn().mockResolvedValue(1),
    quit: jest.fn().mockResolvedValue('OK'),
  }));
});

// Mock fetch for MCP client calls
global.fetch = jest.fn();

// Mock Composio SDK
jest.mock('@composio/sdk', () => ({
  ComposioSDK: jest.fn().mockImplementation(() => ({
    triggers: {
      create: jest.fn().mockResolvedValue({
        id: 'trigger-123',
        status: 'active',
      }),
    },
    tools: {
      execute: jest.fn().mockResolvedValue({
        success: true,
        data: { result: 'test result' },
      }),
    },
  })),
}));

// Setup test data
beforeEach(() => {
  jest.clearAllMocks();
  
  // Mock user exists
  (db.select as jest.Mock).mockReturnValue({
    from: jest.fn().mockReturnValue({
      where: jest.fn().mockReturnValue({
        limit: jest.fn().mockResolvedValue([{ id: 'test-user-id', email: 'test@example.com' }]),
      }),
    }),
  });
  
  // Mock connected account exists
  (db.select as jest.Mock).mockReturnValueOnce({
    from: jest.fn().mockReturnValue({
      where: jest.fn().mockReturnValue({
        limit: jest.fn().mockResolvedValue([{
          id: 'account-123',
          userId: 'test-user-id',
          provider: 'gmail',
          accessToken: 'access-token-123',
          refreshToken: 'refresh-token-123',
        }]),
      }),
    }),
  });
});
