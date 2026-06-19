'use client';

/**
 * WebSocket context — provides real-time messaging across the app.
 */

import React, { createContext, useContext, useEffect, useState, useCallback, ReactNode, useRef } from 'react';
import { WebSocketClient } from '@/lib/websocket';
import { useAuth } from './AuthContext';
import { WSMessageType } from '@/lib/types';

interface WSContextType {
  isConnected: boolean;
  subscribe: (type: WSMessageType | 'connection', handler: (data: any) => void) => () => void;
  sendTypingStart: (channelId: string) => void;
  sendTypingStop: (channelId: string) => void;
  subscribeToChannel: (channelId: string) => void;
}

const WebSocketContext = createContext<WSContextType | null>(null);

export function WebSocketProvider({ children }: { children: ReactNode }) {
  const { token, isAuthenticated } = useAuth();
  const [isConnected, setIsConnected] = useState(false);
  const wsRef = useRef<WebSocketClient | null>(null);

  useEffect(() => {
    if (!isAuthenticated || !token) {
      if (wsRef.current) {
        wsRef.current.disconnect();
        wsRef.current = null;
      }
      setIsConnected(false);
      return;
    }

    const ws = new WebSocketClient(token);
    wsRef.current = ws;

    ws.on('connection' as WSMessageType, (data: any) => {
      setIsConnected(data.status === 'connected');
    });

    ws.connect();

    return () => {
      ws.disconnect();
      wsRef.current = null;
    };
  }, [token, isAuthenticated]);

  const subscribe = useCallback(
    (type: WSMessageType | 'connection', handler: (data: any) => void) => {
      if (wsRef.current) {
        return wsRef.current.on(type, handler);
      }
      return () => {};
    },
    []
  );

  const sendTypingStart = useCallback((channelId: string) => {
    wsRef.current?.sendTypingStart(channelId);
  }, []);

  const sendTypingStop = useCallback((channelId: string) => {
    wsRef.current?.sendTypingStop(channelId);
  }, []);

  const subscribeToChannel = useCallback((channelId: string) => {
    wsRef.current?.subscribeToChannel(channelId);
  }, []);

  return (
    <WebSocketContext.Provider
      value={{
        isConnected,
        subscribe,
        sendTypingStart,
        sendTypingStop,
        subscribeToChannel,
      }}
    >
      {children}
    </WebSocketContext.Provider>
  );
}

export function useWebSocket() {
  const context = useContext(WebSocketContext);
  if (!context) {
    throw new Error('useWebSocket must be used within a WebSocketProvider');
  }
  return context;
}
