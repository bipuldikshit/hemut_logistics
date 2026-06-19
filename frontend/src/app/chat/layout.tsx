'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { useAuth } from '@/context/AuthContext';
import { useWebSocket } from '@/context/WebSocketContext';
import { Channel, User, Message, Shipment } from '@/lib/types';
import { api } from '@/lib/xhr';
import styles from './chat.module.css';

export default function ChatLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { user, isAuthenticated, isLoading, logout } = useAuth();
  const { isConnected, subscribe } = useWebSocket();

  // ── Core state ────────────────────────────────────────────────────────
  const [channels, setChannels] = useState<Channel[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [selectedChannel, setSelectedChannel] = useState<Channel | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [messageInput, setMessageInput] = useState('');
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [typingUsers, setTypingUsers] = useState<Record<string, string[]>>({});
  const [presence, setPresence] = useState<Record<string, string>>({});
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [selectedShipment, setSelectedShipment] = useState<Shipment | null>(null);

  // ── Modal / sidebar state ─────────────────────────────────────────────
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showShipmentSidebar, setShowShipmentSidebar] = useState(false);
  const [showUserList, setShowUserList] = useState(false);
  const [newChannelName, setNewChannelName] = useState('');
  const [newChannelDesc, setNewChannelDesc] = useState('');
  const [userSearchQuery, setUserSearchQuery] = useState('');

  // ── AI state ──────────────────────────────────────────────────────────
  const [aiSummary, setAiSummary] = useState<any>(null);
  const [isAiLoading, setIsAiLoading] = useState(false);
  const [entityData, setEntityData] = useState<any>(null);
  const [isEntityLoading, setIsEntityLoading] = useState(false);
  const [activeRightPanel, setActiveRightPanel] = useState<'ai' | 'entities' | 'shipments' | null>(null);

  // ── Message search state ──────────────────────────────────────────────
  const [showSearch, setShowSearch] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<Message[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const searchInputRef = useRef<HTMLInputElement>(null);

  // ── Refs ──────────────────────────────────────────────────────────────
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messageListRef = useRef<HTMLDivElement>(null);
  const typingTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Ref so WS callbacks always see current channel (avoids stale closure)
  const selectedChannelRef = useRef<Channel | null>(null);
  selectedChannelRef.current = selectedChannel;
  // User lookup map for sender resolution in WS messages
  const usersMapRef = useRef<Record<string, User>>({});

  // ── Auth redirect ─────────────────────────────────────────────────────
  useEffect(() => {
    if (!isLoading && !isAuthenticated) router.push('/login');
  }, [isAuthenticated, isLoading, router]);

  // ── Initial data load ─────────────────────────────────────────────────
  useEffect(() => {
    if (!isAuthenticated) return;
    (async () => {
      try {
        const [channelsRes, usersRes, shipmentsRes] = await Promise.all([
          api.get<Channel[]>('/api/channels'),
          api.get<User[]>('/api/users'),
          api.get<Shipment[]>('/api/shipments'),
        ]);
        setChannels(channelsRes.data);
        setShipments(shipmentsRes.data);
        const umap: Record<string, User> = {};
        usersRes.data.forEach((u: User) => { umap[u.id] = u; });
        usersMapRef.current = umap;
        setUsers(usersRes.data);
        const first = channelsRes.data.find((c: Channel) => !c.is_dm);
        if (first) selectChannel(first);
      } catch (err) {
        console.error('Failed to load initial data:', err);
      }
    })();
  }, [isAuthenticated]);

  // ── WebSocket subscriptions ───────────────────────────────────────────
  useEffect(() => {
    const unsubs: (() => void)[] = [];

    unsubs.push(subscribe('message.new', (data: Message) => {
      const current = selectedChannelRef.current;
      // Enrich sender from user map if backend didn't embed it
      if (!data.sender && data.sender_id && usersMapRef.current[data.sender_id]) {
        data = { ...data, sender: usersMapRef.current[data.sender_id] as any };
      }
      if (data.channel_id === current?.id) {
        setMessages(prev => prev.find(m => m.id === data.id) ? prev : [...prev, data]);
        setTimeout(scrollToBottom, 50);
      }
      // Increment unread for channels not currently viewed
      setChannels(prev => prev.map(ch =>
        ch.id === data.channel_id && ch.id !== current?.id
          ? { ...ch, unread_count: (ch.unread_count || 0) + 1 }
          : ch
      ));
    }));

    unsubs.push(subscribe('typing.start', (data: any) => {
      setTypingUsers(prev => {
        const list = prev[data.channel_id] || [];
        return list.includes(data.username) ? prev : { ...prev, [data.channel_id]: [...list, data.username] };
      });
    }));

    unsubs.push(subscribe('typing.stop', (data: any) => {
      setTypingUsers(prev => ({
        ...prev,
        [data.channel_id]: (prev[data.channel_id] || []).filter(u => u !== data.username),
      }));
    }));

    unsubs.push(subscribe('presence.update', (data: any) => {
      setPresence(prev => ({ ...prev, [data.user_id]: data.status }));
    }));

    unsubs.push(subscribe('presence.sync', (data: Record<string, string>) => {
      setPresence(prev => ({ ...prev, ...data }));
    }));

    return () => unsubs.forEach(u => u());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subscribe]);

  // ── Select channel & load messages ────────────────────────────────────
  const selectChannel = useCallback(async (channel: Channel) => {
    setSelectedChannel(channel);
    selectedChannelRef.current = channel;
    setMessages([]);
    setIsLoadingMessages(true);
    setAiSummary(null);
    setEntityData(null);
    setActiveRightPanel(null);
    setSelectedShipment(null);
    setShowSearch(false);
    setSearchQuery('');
    setSearchResults([]);

    try {
      const res = await api.get(`/api/channels/${channel.id}/messages?limit=50`);
      setMessages(res.data.messages || []);
      setHasMore(res.data.has_more || false);
      setNextCursor(res.data.next_cursor || null);
      api.post(`/api/channels/${channel.id}/read`).catch(() => {});
      setChannels(prev => prev.map(ch => ch.id === channel.id ? { ...ch, unread_count: 0 } : ch));
      setTimeout(scrollToBottom, 100);
    } catch (err) {
      console.error('Failed to load messages:', err);
      setMessages([]);
    } finally {
      setIsLoadingMessages(false);
    }
  }, []);

  // ── Load more (pagination) ────────────────────────────────────────────
  const loadMoreMessages = useCallback(async () => {
    if (!selectedChannel || !hasMore || !nextCursor) return;
    try {
      const res = await api.get(`/api/channels/${selectedChannel.id}/messages?limit=30&cursor=${nextCursor}`);
      setMessages(prev => [...(res.data.messages || []), ...prev]);
      setHasMore(res.data.has_more || false);
      setNextCursor(res.data.next_cursor || null);
    } catch (err) {
      console.error('Failed to load more messages:', err);
    }
  }, [selectedChannel, hasMore, nextCursor]);

  // ── Send message (optimistic) ─────────────────────────────────────────
  const sendMessage = useCallback(async () => {
    if (!messageInput.trim() || !selectedChannel) return;
    const content = messageInput.trim();
    setMessageInput('');

    // /shipment command
    if (content.startsWith('/shipment ')) {
      const trackingId = content.replace('/shipment ', '').trim();
      try {
        const res = await api.get<Shipment>(`/api/shipments/${trackingId}`);
        setSelectedShipment(res.data);
        setActiveRightPanel('shipments');
        setShowShipmentSidebar(true);
        await api.post(`/api/channels/${selectedChannel.id}/messages`, {
          content: `📦 Looked up shipment ${trackingId}`,
          message_type: 'shipment',
          metadata: res.data,
        });
      } catch {
        await api.post(`/api/channels/${selectedChannel.id}/messages`, {
          content: `⚠️ Shipment "${trackingId}" not found in the system`,
          message_type: 'text',
        });
      }
      return;
    }

    // /ask command
    if (content.startsWith('/ask ')) {
      const question = content.replace('/ask ', '').trim();
      setIsAiLoading(true);
      setActiveRightPanel('ai');
      try {
        const res = await api.post('/api/ai/ask', { question, channel_id: selectedChannel.id });
        setAiSummary({ type: 'qa', question, ...res.data });
      } catch (err) {
        console.error('AI Q&A failed:', err);
        setAiSummary({ type: 'qa', question, answer: '⚠️ AI service unavailable.', sources: [] });
      } finally {
        setIsAiLoading(false);
      }
      return;
    }

    // Optimistic message
    const optimisticMsg: Message = {
      id: `optimistic-${Date.now()}`,
      channel_id: selectedChannel.id,
      sender_id: user?.id || '',
      content,
      message_type: 'text',
      metadata: null,
      created_at: new Date().toISOString(),
      sender: user as any,
    };
    setMessages(prev => [...prev, optimisticMsg]);
    setTimeout(scrollToBottom, 50);

    try {
      const res = await api.post<Message>(`/api/channels/${selectedChannel.id}/messages`, {
        content,
        message_type: 'text',
      });
      setMessages(prev => prev.map(m =>
        m.id === optimisticMsg.id ? { ...res.data, sender: res.data.sender || user as any } : m
      ));
    } catch (err) {
      console.error('Failed to send message:', err);
      setMessages(prev => prev.filter(m => m.id !== optimisticMsg.id));
      setMessageInput(content);
    }
  }, [messageInput, selectedChannel, user]);

  // ── Message search ────────────────────────────────────────────────────
  const handleSearch = useCallback(async (q: string) => {
    setSearchQuery(q);
    if (!q.trim() || !selectedChannel) {
      setSearchResults([]);
      return;
    }
    if (q.trim().length < 2) return;

    setIsSearching(true);
    try {
      const res = await api.get(`/api/channels/${selectedChannel.id}/messages/search?q=${encodeURIComponent(q)}&limit=20`);
      setSearchResults(res.data.messages || []);
    } catch (err) {
      console.error('Search failed:', err);
      setSearchResults([]);
    } finally {
      setIsSearching(false);
    }
  }, [selectedChannel]);

  // Debounce search
  const searchDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const handleSearchInput = useCallback((q: string) => {
    setSearchQuery(q);
    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current);
    searchDebounceRef.current = setTimeout(() => handleSearch(q), 350);
  }, [handleSearch]);

  const openSearch = () => {
    setShowSearch(true);
    setTimeout(() => searchInputRef.current?.focus(), 50);
  };

  const closeSearch = () => {
    setShowSearch(false);
    setSearchQuery('');
    setSearchResults([]);
  };

  // ── AI summarize ──────────────────────────────────────────────────────
  const handleSummarize = async () => {
    if (!selectedChannel) return;
    setIsAiLoading(true);
    setAiSummary(null);
    setActiveRightPanel('ai');
    try {
      const res = await api.post(`/api/ai/summarize/${selectedChannel.id}`, { hours: 24 });
      setAiSummary({ type: 'summary', ...res.data });
    } catch (err) {
      console.error('Summarization failed:', err);
      setAiSummary({ type: 'summary', summary: '⚠️ AI summarization temporarily unavailable.', sources: [] });
    } finally {
      setIsAiLoading(false);
    }
  };

  // ── Entity extraction ─────────────────────────────────────────────────
  const handleExtractEntities = async () => {
    if (!selectedChannel) return;
    setIsEntityLoading(true);
    setEntityData(null);
    setActiveRightPanel('entities');
    try {
      const res = await api.post(`/api/ai/extract/${selectedChannel.id}`, { hours: 24 });
      setEntityData(res.data);
    } catch (err) {
      console.error('Entity extraction failed:', err);
      setEntityData({ entities: {}, message_count: 0, error: true });
    } finally {
      setIsEntityLoading(false);
    }
  };

  // ── Typing indicators ─────────────────────────────────────────────────
  const { sendTypingStart, sendTypingStop } = useWebSocket();
  const handleInputChange = useCallback((value: string) => {
    setMessageInput(value);
    if (selectedChannel) {
      sendTypingStart(selectedChannel.id);
      if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current);
      typingTimeoutRef.current = setTimeout(() => sendTypingStop(selectedChannel.id), 2000);
    }
  }, [selectedChannel, sendTypingStart, sendTypingStop]);

  const scrollToBottom = () => messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });

  // ── Create channel ────────────────────────────────────────────────────
  const createChannel = async () => {
    if (!newChannelName.trim()) return;
    try {
      const res = await api.post('/api/channels', {
        name: newChannelName.trim().toLowerCase().replace(/\s+/g, '-'),
        description: newChannelDesc.trim() || null,
      });
      const ch = { ...res.data, unread_count: 0, member_count: 1 };
      setChannels(prev => [...prev, ch]);
      setShowCreateModal(false);
      setNewChannelName('');
      setNewChannelDesc('');
      selectChannel(ch);
    } catch (err: any) {
      alert(err?.message || 'Failed to create channel');
    }
  };

  // ── Start DM ──────────────────────────────────────────────────────────
  const startDM = async (targetUser: User) => {
    try {
      const res = await api.post('/api/channels/dm', { user_id: targetUser.id });
      const dm = { ...res.data, unread_count: 0 };
      setChannels(prev => prev.find(c => c.id === dm.id) ? prev : [...prev, dm]);
      selectChannel(dm);
      setShowUserList(false);
    } catch (err) {
      console.error('Failed to create DM:', err);
    }
  };

  // ── Helpers ───────────────────────────────────────────────────────────
  const getAvatarColor = (name: string) => {
    const colors = ['#6366f1', '#14b8a6', '#f59e0b', '#f43f5e', '#3b82f6', '#a855f7', '#10b981', '#ec4899'];
    return colors[(name || 'u').split('').reduce((a, c) => a + c.charCodeAt(0), 0) % colors.length];
  };

  const formatTime = (ts: string | null) => {
    if (!ts) return '';
    const d = new Date(ts);
    const isToday = d.toDateString() === new Date().toDateString();
    return isToday
      ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      : d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' +
        d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  };

  // ── Loading / unauth guards ───────────────────────────────────────────
  if (isLoading) {
    return (
      <div className={styles.loadingScreen}>
        <div className={styles.loadingLogo}>
          <svg width="48" height="48" viewBox="0 0 44 44" fill="none">
            <rect width="44" height="44" rx="12" fill="url(#lg)" />
            <path d="M12 22L18 16L24 22L30 16L32 18L24 26L18 20L12 26L10 24Z" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
            <defs><linearGradient id="lg" x1="0" y1="0" x2="44" y2="44"><stop stopColor="#6366f1"/><stop offset="1" stopColor="#8b5cf6"/></linearGradient></defs>
          </svg>
        </div>
        <div className={styles.loadingText}>Loading Hemut Logistics…</div>
        <div className="spinner" style={{ width: 28, height: 28 }} />
      </div>
    );
  }
  if (!isAuthenticated) return null;

  const groupChannels = channels.filter(c => !c.is_dm);
  const dmChannels = channels.filter(c => c.is_dm);
  const currentTyping = (selectedChannel ? typingUsers[selectedChannel.id] || [] : []).filter(u => u !== user?.username);

  return (
    <div className={styles.chatApp}>

      {/* ══════════════════ LEFT SIDEBAR ══════════════════ */}
      <aside className={styles.sidebar}>
        <div className={styles.workspaceHeader}>
          <div className={styles.workspaceLogo}>
            <svg width="28" height="28" viewBox="0 0 44 44" fill="none">
              <rect width="44" height="44" rx="10" fill="url(#ws)" />
              <path d="M12 22L18 16L24 22L30 16L32 18L24 26L18 20L12 26L10 24Z" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
              <defs><linearGradient id="ws" x1="0" y1="0" x2="44" y2="44"><stop stopColor="#6366f1"/><stop offset="1" stopColor="#8b5cf6"/></linearGradient></defs>
            </svg>
          </div>
          <div className={styles.workspaceInfo}>
            <div className={styles.workspaceName}>Hemut Logistics</div>
            <div className={styles.connectionStatus}>
              <span className={`${styles.statusDot} ${isConnected ? styles.dotOnline : styles.dotOffline}`} />
              {isConnected ? 'Connected' : 'Reconnecting…'}
            </div>
          </div>
        </div>

        <div className={styles.sidebarContent}>
          {/* Channels */}
          <div className={styles.sidebarSection}>
            <div className={styles.sectionHeader}>
              <span className={styles.sectionTitle}>Channels</span>
              <button className={styles.sectionAddBtn} onClick={() => setShowCreateModal(true)} title="Create Channel" id="create-channel-btn">
                <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M7 1v12M1 7h12" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
              </button>
            </div>
            {groupChannels.map(ch => (
              <button key={ch.id} className={`${styles.channelItem} ${selectedChannel?.id === ch.id ? styles.channelActive : ''}`}
                onClick={() => selectChannel(ch)} id={`channel-${ch.name}`}>
                <span className={styles.channelHash}>#</span>
                <span className={styles.channelName}>{ch.name}</span>
                {(ch.unread_count || 0) > 0 && <span className={styles.unreadBadge}>{ch.unread_count}</span>}
              </button>
            ))}
          </div>

          {/* Direct Messages */}
          <div className={styles.sidebarSection}>
            <div className={styles.sectionHeader}>
              <span className={styles.sectionTitle}>Direct Messages</span>
              <button className={styles.sectionAddBtn} onClick={() => setShowUserList(true)} title="New DM" id="new-dm-btn">
                <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M7 1v12M1 7h12" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
              </button>
            </div>
            {dmChannels.map(ch => {
              const dmUser = ch.dm_user;
              const status = dmUser ? (presence[dmUser.id] || dmUser.status || 'offline') : 'offline';
              return (
                <button key={ch.id} className={`${styles.channelItem} ${styles.dmItem} ${selectedChannel?.id === ch.id ? styles.channelActive : ''}`}
                  onClick={() => selectChannel(ch)} id={`dm-${dmUser?.username}`}>
                  <div className={styles.dmAvatar} style={{ background: getAvatarColor(dmUser?.username || 'u') }}>
                    {(dmUser?.display_name || dmUser?.username || 'U')[0].toUpperCase()}
                    <span className={`${styles.dmPresenceDot} ${styles[`presence_${status}`]}`} />
                  </div>
                  <span className={styles.channelName}>{dmUser?.display_name || dmUser?.username || 'User'}</span>
                  {(ch.unread_count || 0) > 0 && <span className={styles.unreadBadge}>{ch.unread_count}</span>}
                </button>
              );
            })}
            {dmChannels.length === 0 && <div className={styles.emptyDmHint}>Click + to start a conversation</div>}
          </div>

          {/* Shipments */}
          <div className={styles.sidebarSection}>
            <div className={styles.sectionHeader}>
              <span className={styles.sectionTitle}>Shipments</span>
            </div>
            <button className={`${styles.channelItem} ${activeRightPanel === 'shipments' ? styles.channelActive : ''}`}
              onClick={() => { setActiveRightPanel(activeRightPanel === 'shipments' ? null : 'shipments'); setShowShipmentSidebar(true); }}
              id="shipments-toggle">
              <span className={styles.shipmentIcon}>📦</span>
              <span className={styles.channelName}>All Shipments</span>
              <span className={styles.unreadBadge} style={{ background: 'var(--accent-teal)' }}>{shipments.length}</span>
            </button>
          </div>
        </div>

        {/* User footer */}
        <div className={styles.userFooter}>
          <div className={styles.footerAvatar} style={{ background: getAvatarColor(user?.username || 'u') }}>
            {(user?.display_name || user?.username || 'U')[0].toUpperCase()}
            <span className={styles.footerPresenceDot} />
          </div>
          <div className={styles.userInfo}>
            <div className={styles.userName}>{user?.display_name || user?.username}</div>
            <div className={styles.userStatus}><span className={styles.onlineDot} />Online</div>
          </div>
          <button className={styles.logoutBtn} onClick={logout} title="Logout" id="logout-btn">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
              <path d="M6 14H3a1 1 0 01-1-1V3a1 1 0 011-1h3M11 11l3-3-3-3M6 8h8"/>
            </svg>
          </button>
        </div>
      </aside>

      {/* ══════════════════ MAIN AREA ══════════════════ */}
      <main className={styles.mainArea}>
        {selectedChannel ? (
          <>
            {/* ─── Channel Header ─────────────────────────────────── */}
            <div className={styles.channelHeader}>
              <div className={styles.channelHeaderLeft}>
                {selectedChannel.is_dm && selectedChannel.dm_user ? (
                  <div className={styles.dmHeaderAvatar} style={{ background: getAvatarColor(selectedChannel.dm_user.username) }}>
                    {(selectedChannel.dm_user.display_name || selectedChannel.dm_user.username)[0].toUpperCase()}
                    <span className={`${styles.dmPresenceDot} ${styles[`presence_${presence[selectedChannel.dm_user.id] || 'offline'}`]}`} />
                  </div>
                ) : (
                  <span className={styles.headerHash}>#</span>
                )}
                <div>
                  <h1 className={styles.channelHeaderName}>
                    {selectedChannel.is_dm
                      ? (selectedChannel.dm_user?.display_name || selectedChannel.dm_user?.username)
                      : selectedChannel.name}
                  </h1>
                  {selectedChannel.is_dm && selectedChannel.dm_user ? (
                    <div className={styles.dmHeaderStatus}>
                      {presence[selectedChannel.dm_user.id] === 'online' ? '🟢 Online'
                        : presence[selectedChannel.dm_user.id] === 'away' ? '🟡 Away' : '⚫ Offline'}
                    </div>
                  ) : selectedChannel.description ? (
                    <span className={styles.channelHeaderDesc}>{selectedChannel.description}</span>
                  ) : null}
                </div>
              </div>

              <div className={styles.headerActions}>
                {/* Search */}
                <button className={`${styles.iconBtn} ${showSearch ? styles.iconBtnActive : ''}`}
                  onClick={() => showSearch ? closeSearch() : openSearch()} title="Search messages" id="search-btn">
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                    <circle cx="7" cy="7" r="5"/><path d="M11 11l3 3"/>
                  </svg>
                </button>

                {/* Entity Extraction */}
                <button className={`${styles.iconBtn} ${activeRightPanel === 'entities' ? styles.iconBtnActive : ''}`}
                  onClick={handleExtractEntities} title="Extract logistics entities (tracking IDs, ETAs, escalations)" id="extract-btn"
                  disabled={isEntityLoading}>
                  {isEntityLoading
                    ? <div className="spinner" style={{ width: 14, height: 14 }} />
                    : <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                        <path d="M3 4h10M3 8h7M3 12h5"/><circle cx="13" cy="10" r="2.5"/>
                      </svg>
                  }
                </button>

                {/* AI Summary */}
                <button className={`${styles.catchMeUpBtn} ${activeRightPanel === 'ai' && aiSummary ? styles.catchMeUpActive : ''}`}
                  onClick={handleSummarize} disabled={isAiLoading} title="AI summary of last 24h" id="summarize-btn">
                  {isAiLoading
                    ? <div className="spinner" style={{ width: 14, height: 14 }} />
                    : <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                        <path d="M8 1v2M8 13v2M3.5 3.5l1.4 1.4M11.1 11.1l1.4 1.4M1 8h2M13 8h2M3.5 12.5l1.4-1.4M11.1 4.9l1.4-1.4"/>
                      </svg>
                  }
                  <span>Catch me up</span>
                </button>

                {/* Shipments toggle */}
                <button className={`${styles.iconBtn} ${activeRightPanel === 'shipments' ? styles.iconBtnActive : ''}`}
                  onClick={() => { setActiveRightPanel(activeRightPanel === 'shipments' ? null : 'shipments'); setShowShipmentSidebar(true); }}
                  title="Shipments panel" id="toggle-shipments">
                  <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.5">
                    <rect x="2" y="4" width="14" height="10" rx="2"/><path d="M6 4V2M12 4V2M2 8h14"/>
                  </svg>
                </button>
              </div>
            </div>

            {/* ─── Search bar (slides down from header) ─────────── */}
            {showSearch && (
              <div className={styles.searchBar}>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" style={{ flexShrink: 0, color: 'var(--text-muted)' }}>
                  <circle cx="7" cy="7" r="5"/><path d="M11 11l3 3"/>
                </svg>
                <input
                  ref={searchInputRef}
                  className={styles.searchInput}
                  value={searchQuery}
                  onChange={e => handleSearchInput(e.target.value)}
                  placeholder={`Search in #${selectedChannel.name}…`}
                  id="message-search-input"
                  onKeyDown={e => e.key === 'Escape' && closeSearch()}
                />
                {isSearching && <div className="spinner" style={{ width: 14, height: 14, flexShrink: 0 }} />}
                {searchQuery && (
                  <span className={styles.searchCount}>
                    {searchResults.length} result{searchResults.length !== 1 ? 's' : ''}
                  </span>
                )}
                <button className={styles.searchCloseBtn} onClick={closeSearch}>
                  <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="M3 3l8 8M11 3l-8 8"/>
                  </svg>
                </button>
              </div>
            )}

            {/* ─── Search Results ────────────────────────────────── */}
            {showSearch && searchQuery && (
              <div className={styles.searchResults}>
                {searchResults.length === 0 && !isSearching ? (
                  <div className={styles.searchEmpty}>
                    No messages found matching "<strong>{searchQuery}</strong>"
                  </div>
                ) : (
                  searchResults.map(msg => {
                    const sender = msg.sender || usersMapRef.current[msg.sender_id];
                    const name = (sender as any)?.display_name || (sender as any)?.username || 'Unknown';
                    return (
                      <div key={msg.id} className={styles.searchResultItem}>
                        <div className={styles.searchResultAvatar} style={{ background: getAvatarColor((sender as any)?.username || 'u') }}>
                          {name[0].toUpperCase()}
                        </div>
                        <div className={styles.searchResultBody}>
                          <div className={styles.searchResultMeta}>
                            <strong>{name}</strong>
                            <span className={styles.searchResultTime}>{formatTime(msg.created_at)}</span>
                          </div>
                          <p className={styles.searchResultText}
                            dangerouslySetInnerHTML={{
                              __html: msg.content.replace(
                                new RegExp(`(${searchQuery.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi'),
                                '<mark>$1</mark>'
                              )
                            }}
                          />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            )}

            {/* ─── Messages ─────────────────────────────────────── */}
            {(!showSearch || !searchQuery) && (
              <div className={styles.messagesArea} ref={messageListRef}>
                {hasMore && (
                  <button className={styles.loadMoreBtn} onClick={loadMoreMessages} id="load-more-btn">
                    ↑ Load earlier messages
                  </button>
                )}

                {isLoadingMessages ? (
                  <div className={styles.messagesLoading}>
                    <div className="spinner" /><span>Loading messages…</span>
                  </div>
                ) : messages.length === 0 ? (
                  <div className={styles.emptyMessages}>
                    <div className={styles.emptyIcon}>{selectedChannel.is_dm ? '💬' : '#'}</div>
                    <h3>{selectedChannel.is_dm
                      ? `Start a conversation with ${selectedChannel.dm_user?.display_name || selectedChannel.dm_user?.username}`
                      : `Welcome to #${selectedChannel.name}`}
                    </h3>
                    <p>{selectedChannel.is_dm
                      ? 'Send a message to get started.'
                      : selectedChannel.description || 'This is the beginning of this channel.'}
                    </p>
                  </div>
                ) : (
                  messages.map((msg, i) => {
                    const prev = messages[i - 1];
                    const showHeader = !prev || prev.sender_id !== msg.sender_id ||
                      (msg.created_at && prev.created_at &&
                        new Date(msg.created_at).getTime() - new Date(prev.created_at).getTime() > 300000);
                    const isOwn = msg.sender_id === user?.id;
                    const isSystem = msg.message_type === 'system';
                    const isShipment = msg.message_type === 'shipment';
                    const isOptimistic = msg.id.startsWith('optimistic-');
                    const sender = msg.sender || usersMapRef.current[msg.sender_id];
                    const senderName = (sender as any)?.display_name || (sender as any)?.username || 'Unknown';
                    const senderUsername = (sender as any)?.username || msg.sender_id;

                    if (isSystem) {
                      return <div key={msg.id} className={styles.systemMessage}><span>{msg.content}</span></div>;
                    }

                    const msgContent = isShipment && msg.metadata ? (
                      <div className={styles.shipmentCard}
                        onClick={() => { setSelectedShipment(msg.metadata as any); setActiveRightPanel('shipments'); setShowShipmentSidebar(true); }}>
                        <div className={styles.shipmentCardHeader}>
                          <span>📦</span><strong>{(msg.metadata as any).tracking_id}</strong>
                          <span className={`${styles.statusBadge} ${styles[`status_${(msg.metadata as any).status}`]}`}>
                            {(msg.metadata as any).status?.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <div className={styles.shipmentCardRoute}>{(msg.metadata as any).origin} → {(msg.metadata as any).destination}</div>
                        {(msg.metadata as any).eta && <div className={styles.shipmentCardEta}>ETA: {formatTime((msg.metadata as any).eta)}</div>}
                      </div>
                    ) : (
                      <p className={styles.msgText}>{msg.content}</p>
                    );

                    return (
                      <div key={msg.id} className={`${styles.messageRow} ${showHeader ? styles.messageWithHeader : styles.messageGrouped} ${isOptimistic ? styles.messageOptimistic : ''}`}>
                        {showHeader ? (
                          <div className={styles.messageHeader}>
                            <div className={styles.msgAvatar} style={{ background: getAvatarColor(senderUsername) }}>
                              {senderName[0].toUpperCase()}
                            </div>
                            <div className={styles.messageHeaderRight}>
                              <div className={styles.messageHeaderMeta}>
                                <span className={`${styles.messageSender} ${isOwn ? styles.messageSenderOwn : ''}`}>{senderName}</span>
                                <span className={styles.messageTime}>{formatTime(msg.created_at)}</span>
                              </div>
                              <div className={styles.messageContent}>{msgContent}</div>
                            </div>
                          </div>
                        ) : (
                          <div className={styles.messageGroupedRow}>
                            <span className={styles.groupedTime}>{formatTime(msg.created_at)}</span>
                            <div className={styles.messageContent}>{msgContent}</div>
                          </div>
                        )}
                      </div>
                    );
                  })
                )}

                {currentTyping.length > 0 && (
                  <div className={styles.typingIndicator}>
                    <div className={styles.typingDots}><span/><span/><span/></div>
                    <span className={styles.typingText}>
                      {currentTyping.length === 1 ? `${currentTyping[0]} is typing…` : `${currentTyping.join(', ')} are typing…`}
                    </span>
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>
            )}

            {/* ─── Message Input ─────────────────────────────────── */}
            <div className={styles.inputArea}>
              <div className={styles.inputWrapper}>
                <textarea className={styles.messageInput} value={messageInput}
                  onChange={e => handleInputChange(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); } }}
                  placeholder={selectedChannel.is_dm
                    ? `Message ${selectedChannel.dm_user?.display_name || selectedChannel.dm_user?.username}…`
                    : `Message #${selectedChannel.name}… (try /shipment HMT-2024-001 or /ask <question>)`}
                  rows={1} id="message-input"
                />
                <button className={styles.sendBtn} onClick={sendMessage} disabled={!messageInput.trim()} id="send-btn">
                  <svg width="18" height="18" viewBox="0 0 18 18" fill="none"><path d="M2 9l14-7-4 16-4-6-6-3z" fill="currentColor"/></svg>
                </button>
              </div>
              <div className={styles.inputHint}>
                <code>/shipment &lt;id&gt;</code> to track · <code>/ask &lt;question&gt;</code> for AI Q&amp;A · <kbd>Shift+Enter</kbd> for newline
              </div>
            </div>
          </>
        ) : (
          <div className={styles.noChannel}>
            <div className={styles.noChannelIcon}>
              <svg width="64" height="64" viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth="1.5" opacity="0.3">
                <rect x="8" y="14" width="48" height="36" rx="6"/><path d="M8 24h48M22 14v-6M42 14v-6"/>
              </svg>
            </div>
            <h2>Select a channel or DM</h2>
            <p>Choose a conversation from the sidebar to get started</p>
          </div>
        )}
      </main>

      {/* ══════════════════ RIGHT PANELS ══════════════════ */}

      {/* ─── AI Summary / Q&A Panel ───────────────────────────────────── */}
      {activeRightPanel === 'ai' && (aiSummary || isAiLoading) && (
        <aside className={styles.rightPanel}>
          <div className={styles.panelHeader}>
            <div className={styles.panelTitle}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                <path d="M8 1v2M8 13v2M3.5 3.5l1.4 1.4M11.1 11.1l1.4 1.4M1 8h2M13 8h2M3.5 12.5l1.4-1.4M11.1 4.9l1.4-1.4"/>
              </svg>
              <span>{aiSummary?.type === 'summary' ? 'AI Summary' : 'AI Answer'}</span>
            </div>
            <button className={styles.panelCloseBtn} onClick={() => { setActiveRightPanel(null); setAiSummary(null); }}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8"/></svg>
            </button>
          </div>
          <div className={styles.panelContent}>
            {isAiLoading ? (
              <div className={styles.panelLoading}><div className="spinner"/><span>AI is thinking…</span></div>
            ) : aiSummary ? (
              <>
                <div className={styles.aiLabel}>⚡ AI Generated</div>
                {aiSummary.question && (
                  <div className={styles.aiQuestion}><strong>Q:</strong> {aiSummary.question}</div>
                )}
                <div className={styles.aiText}>
                  {(aiSummary.summary || aiSummary.answer || '').split('\n').map((line: string, i: number) =>
                    line.trim() ? <p key={i} className={styles.aiLine}>{line}</p> : <br key={i} />
                  )}
                </div>
                {aiSummary.message_count != null && (
                  <div className={styles.aiMeta}>Based on {aiSummary.message_count} messages</div>
                )}
                {aiSummary.sources?.length > 0 && (
                  <div className={styles.aiSources}>
                    <div className={styles.aiSourcesTitle}>Sources</div>
                    {aiSummary.sources.map((s: any, i: number) => (
                      <div key={i} className={styles.aiSource}>
                        <div className={styles.aiSourceMeta}><strong>{s.sender}</strong><span className={styles.aiSourceTime}>{s.timestamp}</span></div>
                        <p className={styles.aiSourcePreview}>{s.preview}</p>
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : null}
          </div>
        </aside>
      )}

      {/* ─── Entity Extraction Panel ──────────────────────────────────── */}
      {activeRightPanel === 'entities' && (entityData || isEntityLoading) && (
        <aside className={styles.rightPanel}>
          <div className={styles.panelHeader}>
            <div className={styles.panelTitle}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                <path d="M3 4h10M3 8h7M3 12h5"/><circle cx="13" cy="10" r="2.5"/>
              </svg>
              <span>Logistics Entities</span>
            </div>
            <button className={styles.panelCloseBtn} onClick={() => { setActiveRightPanel(null); setEntityData(null); }}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8"/></svg>
            </button>
          </div>
          <div className={styles.panelContent}>
            {isEntityLoading ? (
              <div className={styles.panelLoading}><div className="spinner"/><span>Extracting entities…</span></div>
            ) : entityData ? (
              <>
                <div className={styles.aiLabel}>🔍 Extracted from {entityData.message_count} messages</div>

                {/* Tracking IDs */}
                {entityData.entities?.tracking_ids?.length > 0 && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>📦 Tracking IDs</div>
                    <div className={styles.entityTags}>
                      {entityData.entities.tracking_ids.map((id: string) => (
                        <span key={id} className={`${styles.entityTag} ${styles.entityTagTracking}`}>{id}</span>
                      ))}
                    </div>
                  </div>
                )}

                {/* PO Numbers */}
                {entityData.entities?.po_numbers?.length > 0 && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>📄 PO / BOL Numbers</div>
                    <div className={styles.entityTags}>
                      {entityData.entities.po_numbers.map((n: string) => (
                        <span key={n} className={`${styles.entityTag} ${styles.entityTagPO}`}>{n}</span>
                      ))}
                    </div>
                  </div>
                )}

                {/* ETAs */}
                {entityData.entities?.etas?.length > 0 && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>⏰ ETAs & Time References</div>
                    <div className={styles.entityTags}>
                      {entityData.entities.etas.map((eta: string, i: number) => (
                        <span key={i} className={`${styles.entityTag} ${styles.entityTagEta}`}>{eta}</span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Escalations */}
                {entityData.entities?.escalations?.length > 0 && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>⚠️ Escalations</div>
                    {entityData.entities.escalations.map((e: any, i: number) => (
                      <div key={i} className={`${styles.entityAlert} ${styles.entityAlertEscalation}`}>
                        <div className={styles.entityAlertMeta}><strong>{e.sender}</strong><span>{e.timestamp}</span></div>
                        <p>{e.text}</p>
                      </div>
                    ))}
                  </div>
                )}

                {/* Action items */}
                {entityData.entities?.action_items?.length > 0 && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>✅ Action Items</div>
                    {entityData.entities.action_items.map((a: any, i: number) => (
                      <div key={i} className={`${styles.entityAlert} ${styles.entityAlertAction}`}>
                        <div className={styles.entityAlertMeta}><strong>{a.sender}</strong><span>{a.timestamp}</span></div>
                        <p>{a.text}</p>
                      </div>
                    ))}
                  </div>
                )}

                {/* AI-enriched summary */}
                {entityData.ai_summary && (
                  <div className={styles.entitySection}>
                    <div className={styles.entitySectionTitle}>🤖 AI Analysis</div>
                    <div className={styles.aiText}>
                      {entityData.ai_summary.split('\n').map((line: string, i: number) =>
                        line.trim() ? <p key={i} className={styles.aiLine}>{line}</p> : <br key={i}/>
                      )}
                    </div>
                  </div>
                )}

                {!entityData.entities?.tracking_ids?.length &&
                 !entityData.entities?.escalations?.length &&
                 !entityData.entities?.action_items?.length && (
                  <div className={styles.panelEmpty}>
                    <p>No logistics entities detected in the last 24 hours.</p>
                    <p style={{ fontSize: '0.8rem' }}>Try mentioning tracking IDs (HMT-xxxx-xxx), ETAs, or flagging messages with "urgent" / "delayed".</p>
                  </div>
                )}
              </>
            ) : null}
          </div>
        </aside>
      )}

      {/* ─── Shipments Panel ──────────────────────────────────────────── */}
      {activeRightPanel === 'shipments' && showShipmentSidebar && (
        <aside className={styles.rightPanel}>
          <div className={styles.panelHeader}>
            <div className={styles.panelTitle}><span>📦</span><span>Shipments</span></div>
            <button className={styles.panelCloseBtn} onClick={() => { setActiveRightPanel(null); setShowShipmentSidebar(false); setSelectedShipment(null); }}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8"/></svg>
            </button>
          </div>
          <div className={styles.panelContent} style={{ padding: 0 }}>
            {selectedShipment ? (
              <div className={styles.shipmentDetail}>
                <button className={styles.backBtn} onClick={() => setSelectedShipment(null)}>← Back to list</button>
                <div className={styles.shipmentDetailCard}>
                  <div className={styles.shipmentTrackingId}>{selectedShipment.tracking_id}</div>
                  <span className={`${styles.statusBadge} ${styles[`status_${selectedShipment.status}`]}`}>
                    {selectedShipment.status.replace(/_/g, ' ')}
                  </span>
                  <div className={styles.shipmentRoute}>
                    <div className={styles.routePoint}>
                      <div className={styles.routeDot} style={{ background: 'var(--accent-teal)' }}/>
                      <div><div className={styles.routeLabel}>Origin</div><div className={styles.routeValue}>{selectedShipment.origin}</div></div>
                    </div>
                    <div className={styles.routeLine}/>
                    <div className={styles.routePoint}>
                      <div className={styles.routeDot} style={{ background: 'var(--accent-primary)' }}/>
                      <div><div className={styles.routeLabel}>Destination</div><div className={styles.routeValue}>{selectedShipment.destination}</div></div>
                    </div>
                  </div>
                  <div className={styles.shipmentMeta}>
                    {selectedShipment.carrier && <div className={styles.metaRow}><span className={styles.metaLabel}>Carrier</span><span>{selectedShipment.carrier}</span></div>}
                    {selectedShipment.eta && <div className={styles.metaRow}><span className={styles.metaLabel}>ETA</span><span>{formatTime(selectedShipment.eta)}</span></div>}
                    {selectedShipment.weight_kg && <div className={styles.metaRow}><span className={styles.metaLabel}>Weight</span><span>{selectedShipment.weight_kg} kg</span></div>}
                  </div>
                  {selectedShipment.items && (
                    <div className={styles.shipmentItems}>
                      <div className={styles.shipmentItemsTitle}>Items</div>
                      {(selectedShipment.items as any[]).map((item, i) => (
                        <div key={i} className={styles.itemRow}><span>{item.name}</span><span className={styles.itemQty}>×{item.qty}</span></div>
                      ))}
                    </div>
                  )}
                  {selectedShipment.notes && (
                    <div className={styles.shipmentNotes}>
                      <div className={styles.shipmentItemsTitle}>Notes</div>
                      <p>{selectedShipment.notes}</p>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div className={styles.shipmentList}>
                {shipments.map(s => (
                  <div key={s.id} className={styles.shipmentListItem} onClick={() => setSelectedShipment(s)}>
                    <div className={styles.shipmentListHeader}>
                      <strong className={styles.shipmentListId}>{s.tracking_id}</strong>
                      <span className={`${styles.statusBadge} ${styles[`status_${s.status}`]}`}>{s.status.replace(/_/g, ' ')}</span>
                    </div>
                    <div className={styles.shipmentListRoute}>{s.origin} → {s.destination}</div>
                    {s.eta && <div className={styles.shipmentListEta}>ETA: {formatTime(s.eta)}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      )}

      {/* ══════════════════ MODALS ══════════════════ */}

      {/* Create Channel */}
      {showCreateModal && (
        <div className={styles.modalOverlay} onClick={() => setShowCreateModal(false)}>
          <div className={styles.modal} onClick={e => e.stopPropagation()}>
            <div className={styles.modalHeader}>
              <h3 className={styles.modalTitle}>Create a Channel</h3>
              <button className={styles.panelCloseBtn} onClick={() => setShowCreateModal(false)}>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8"/></svg>
              </button>
            </div>
            <div className={styles.modalBody}>
              <div className={styles.fieldGroup}>
                <label className={styles.fieldLabel}>Channel Name</label>
                <input className={styles.fieldInput} value={newChannelName}
                  onChange={e => setNewChannelName(e.target.value)}
                  placeholder="e.g. route-west" autoFocus id="new-channel-name"
                  onKeyDown={e => e.key === 'Enter' && createChannel()} />
              </div>
              <div className={styles.fieldGroup}>
                <label className={styles.fieldLabel}>Description <span style={{ opacity: 0.5 }}>(optional)</span></label>
                <input className={styles.fieldInput} value={newChannelDesc}
                  onChange={e => setNewChannelDesc(e.target.value)}
                  placeholder="What's this channel about?" id="new-channel-desc"
                  onKeyDown={e => e.key === 'Enter' && createChannel()} />
              </div>
            </div>
            <div className={styles.modalFooter}>
              <button className={styles.btnSecondary} onClick={() => setShowCreateModal(false)}>Cancel</button>
              <button className={styles.btnPrimary} onClick={createChannel} disabled={!newChannelName.trim()} id="create-channel-submit">Create Channel</button>
            </div>
          </div>
        </div>
      )}

      {/* New DM */}
      {showUserList && (
        <div className={styles.modalOverlay} onClick={() => setShowUserList(false)}>
          <div className={styles.modal} onClick={e => e.stopPropagation()}>
            <div className={styles.modalHeader}>
              <h3 className={styles.modalTitle}>New Direct Message</h3>
              <button className={styles.panelCloseBtn} onClick={() => setShowUserList(false)}>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2"><path d="M4 4l8 8M12 4l-8 8"/></svg>
              </button>
            </div>
            <div className={styles.modalBody}>
              <input className={styles.fieldInput} value={userSearchQuery}
                onChange={e => setUserSearchQuery(e.target.value)}
                placeholder="Search by name or username…" autoFocus id="dm-search" />
              <div className={styles.userList}>
                {users
                  .filter(u => u.id !== user?.id)
                  .filter(u => !userSearchQuery ||
                    u.username.toLowerCase().includes(userSearchQuery.toLowerCase()) ||
                    (u.display_name || '').toLowerCase().includes(userSearchQuery.toLowerCase()))
                  .map(u => {
                    const status = presence[u.id] || u.status || 'offline';
                    return (
                      <button key={u.id} className={styles.userListItem} onClick={() => startDM(u)} id={`dm-user-${u.username}`}>
                        <div className={styles.userListAvatar} style={{ background: getAvatarColor(u.username) }}>
                          {(u.display_name || u.username)[0].toUpperCase()}
                          <span className={`${styles.dmPresenceDot} ${styles[`presence_${status}`]}`}/>
                        </div>
                        <div className={styles.userListInfo}>
                          <div className={styles.userListName}>{u.display_name || u.username}</div>
                          <div className={styles.userListUsername}>@{u.username}</div>
                        </div>
                        <div className={`${styles.userListStatus} ${styles[`statusText_${status}`]}`}>{status}</div>
                      </button>
                    );
                  })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
