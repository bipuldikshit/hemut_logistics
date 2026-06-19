/**
 * WebSocket client with automatic reconnection and exponential backoff.
 *
 * Features:
 * - JWT authentication on connect
 * - Automatic reconnection with exponential backoff
 * - Heartbeat ping/pong for connection health
 * - Event emitter pattern for type-safe message handling
 * - Message queue for offline messages
 */

import { WSMessage, WSMessageType } from './types';

type MessageHandler = (data: any) => void;

export class WebSocketClient {
  private ws: WebSocket | null = null;
  private url: string;
  private token: string;
  private handlers: Map<WSMessageType, Set<MessageHandler>> = new Map();
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 20;
  private baseDelay = 1000;
  private maxDelay = 30000;
  private heartbeatInterval: ReturnType<typeof setInterval> | null = null;
  private reconnectTimeout: ReturnType<typeof setTimeout> | null = null;
  private isManualClose = false;
  private messageQueue: WSMessage[] = [];
  private _isConnected = false;

  constructor(token: string) {
    const wsBase = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000';
    this.url = `${wsBase}/ws?token=${token}`;
    this.token = token;
  }

  get isConnected(): boolean {
    return this._isConnected;
  }

  connect(): void {
    if (this.ws?.readyState === WebSocket.OPEN) return;

    try {
      this.ws = new WebSocket(this.url);

      this.ws.onopen = () => {
        console.log('[WS] Connected');
        this._isConnected = true;
        this.reconnectAttempts = 0;
        this.startHeartbeat();
        this.flushQueue();
        this.emit('connection', { status: 'connected' });
      };

      this.ws.onmessage = (event: MessageEvent) => {
        try {
          const message: WSMessage = JSON.parse(event.data);

          if (message.type === 'ping') {
            this.send({ type: 'heartbeat' as WSMessageType, data: {} });
            return;
          }

          if (message.type === 'heartbeat_ack') {
            return;
          }

          // Dispatch to registered handlers
          const handlers = this.handlers.get(message.type);
          if (handlers) {
            handlers.forEach((handler) => handler(message.data));
          }
        } catch (e) {
          console.warn('[WS] Failed to parse message:', e);
        }
      };

      this.ws.onclose = (event) => {
        console.log('[WS] Disconnected:', event.code, event.reason);
        this._isConnected = false;
        this.stopHeartbeat();
        this.emit('connection', { status: 'disconnected' });

        if (!this.isManualClose) {
          this.scheduleReconnect();
        }
      };

      this.ws.onerror = (error) => {
        console.error('[WS] Error:', error);
        this.emit('connection', { status: 'error' });
      };
    } catch (e) {
      console.error('[WS] Failed to connect:', e);
      this.scheduleReconnect();
    }
  }

  disconnect(): void {
    this.isManualClose = true;
    this.stopHeartbeat();
    if (this.reconnectTimeout) {
      clearTimeout(this.reconnectTimeout);
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this._isConnected = false;
  }

  on(type: WSMessageType | 'connection', handler: MessageHandler): () => void {
    const key = type as WSMessageType;
    if (!this.handlers.has(key)) {
      this.handlers.set(key, new Set());
    }
    this.handlers.get(key)!.add(handler);

    // Return unsubscribe function
    return () => {
      this.handlers.get(key)?.delete(handler);
    };
  }

  private emit(type: string, data: any): void {
    const handlers = this.handlers.get(type as WSMessageType);
    if (handlers) {
      handlers.forEach((handler) => handler(data));
    }
  }

  send(message: WSMessage): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    } else {
      // Queue message for later
      this.messageQueue.push(message);
    }
  }

  sendTypingStart(channelId: string): void {
    this.send({ type: 'typing.start', data: { channel_id: channelId } });
  }

  sendTypingStop(channelId: string): void {
    this.send({ type: 'typing.stop', data: { channel_id: channelId } });
  }

  sendPresenceUpdate(status: 'online' | 'away'): void {
    this.send({ type: 'presence.update', data: { status } });
  }

  subscribeToChannel(channelId: string): void {
    this.send({ type: 'subscribe' as WSMessageType, data: { channel_id: channelId } });
  }

  private startHeartbeat(): void {
    this.heartbeatInterval = setInterval(() => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        this.send({ type: 'heartbeat' as WSMessageType, data: {} });
      }
    }, 30000);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatInterval) {
      clearInterval(this.heartbeatInterval);
      this.heartbeatInterval = null;
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      console.log('[WS] Max reconnect attempts reached');
      return;
    }

    const delay = Math.min(
      this.baseDelay * Math.pow(2, this.reconnectAttempts),
      this.maxDelay
    );

    console.log(`[WS] Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts + 1})`);

    this.reconnectTimeout = setTimeout(() => {
      this.reconnectAttempts++;
      this.connect();
    }, delay);
  }

  private flushQueue(): void {
    while (this.messageQueue.length > 0) {
      const message = this.messageQueue.shift()!;
      this.send(message);
    }
  }
}
