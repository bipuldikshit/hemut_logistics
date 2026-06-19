/**
 * TypeScript type definitions for the Hemut Logistics platform.
 */

export interface User {
  id: string;
  username: string;
  email: string;
  display_name: string | null;
  avatar_url: string | null;
  status: 'online' | 'offline' | 'away';
  created_at: string | null;
}

export interface Channel {
  id: string;
  name: string;
  description: string | null;
  is_dm: boolean;
  created_by: string | null;
  created_at: string | null;
  unread_count: number;
  member_count: number;
  members?: User[];
  dm_user?: User;
}

export interface Message {
  id: string;
  channel_id: string;
  sender_id: string;
  content: string;
  message_type: 'text' | 'system' | 'ai' | 'shipment';
  metadata: Record<string, any> | null;
  created_at: string | null;
  sender: {
    id: string;
    username: string;
    display_name: string;
    avatar_url: string | null;
  } | null;
}

export interface MessageListResponse {
  messages: Message[];
  has_more: boolean;
  next_cursor: string | null;
}

export interface Shipment {
  id: string;
  tracking_id: string;
  origin: string;
  destination: string;
  status: 'pending' | 'in_transit' | 'delivered' | 'delayed' | 'customs_hold';
  eta: string | null;
  carrier: string | null;
  weight_kg: string | null;
  items: Array<{ name: string; qty: number }> | null;
  notes: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export interface AISummaryResponse {
  summary: string;
  message_count: number;
  sources: Array<{
    sender: string;
    timestamp: string;
    preview: string;
  }>;
  error?: string;
}

export interface AIAskResponse {
  answer: string;
  sources: Array<{
    sender: string;
    channel: string;
    timestamp: string;
    preview: string;
  }>;
  error?: string;
}

// WebSocket message types
export type WSMessageType =
  | 'message.new'
  | 'presence.update'
  | 'presence.sync'
  | 'typing.start'
  | 'typing.stop'
  | 'channel.update'
  | 'ai.response'
  | 'heartbeat'
  | 'heartbeat_ack'
  | 'ping'
  | 'error';

export interface WSMessage {
  type: WSMessageType;
  data: any;
}
