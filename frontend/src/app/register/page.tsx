'use client';

import React, { useState, FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { useAuth } from '@/context/AuthContext';
import styles from '../login/auth.module.css';

export default function RegisterPage() {
  const router = useRouter();
  const { register, error, clearError, isLoading } = useAuth();
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [localError, setLocalError] = useState('');

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLocalError('');
    clearError();

    // Client-side validation
    if (!username.trim() || username.length < 3) {
      setLocalError('Username must be at least 3 characters');
      return;
    }
    if (!/^[a-zA-Z0-9_-]+$/.test(username)) {
      setLocalError('Username can only contain letters, numbers, hyphens, and underscores');
      return;
    }
    if (!email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setLocalError('Please enter a valid email address');
      return;
    }
    if (password.length < 6) {
      setLocalError('Password must be at least 6 characters');
      return;
    }

    try {
      await register(username.trim(), email.trim(), password, displayName.trim() || undefined);
      router.push('/chat');
    } catch {
      // Error handled by AuthContext
    }
  };

  return (
    <div className={styles.authPage}>
      <div className={styles.bgOrb1} />
      <div className={styles.bgOrb2} />
      <div className={styles.bgOrb3} />
      <div className={styles.bgGrid} />

      <div className={styles.authContainer}>
        <div className={styles.brand}>
          <div className={styles.logo}>
            <svg width="44" height="44" viewBox="0 0 44 44" fill="none">
              <rect width="44" height="44" rx="12" fill="url(#grad2)" />
              <path d="M12 22L18 16L24 22L30 16L32 18L24 26L18 20L12 26L10 24L18 16" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" transform="translate(0, 2)"/>
              <path d="M14 28H30" stroke="white" strokeWidth="2" strokeLinecap="round" opacity="0.6"/>
              <defs>
                <linearGradient id="grad2" x1="0" y1="0" x2="44" y2="44">
                  <stop stopColor="#6366f1" />
                  <stop offset="1" stopColor="#8b5cf6" />
                </linearGradient>
              </defs>
            </svg>
          </div>
          <h1 className={styles.brandName}>Hemut Logistics</h1>
          <p className={styles.brandTagline}>Join your logistics team</p>
        </div>

        <form onSubmit={handleSubmit} className={styles.authForm}>
          <h2 className={styles.formTitle}>Create account</h2>
          <p className={styles.formSubtitle}>Get started with Hemut Logistics</p>

          {(error || localError) && (
            <div className={styles.errorAlert}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
                <path d="M8 1a7 7 0 100 14A7 7 0 008 1zM7 5h2v4H7V5zm0 5h2v2H7v-2z"/>
              </svg>
              <span>{localError || error}</span>
            </div>
          )}

          <div className={styles.fieldGroup}>
            <label htmlFor="display-name" className={styles.label}>Display Name</label>
            <input
              id="display-name"
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="e.g. Jane Chen"
              className={styles.input}
              autoFocus
            />
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="reg-username" className={styles.label}>Username</label>
            <input
              id="reg-username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g. dispatcher_jane"
              className={styles.input}
              autoComplete="username"
            />
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="reg-email" className={styles.label}>Email</label>
            <input
              id="reg-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="jane@hemut.com"
              className={styles.input}
              autoComplete="email"
            />
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="reg-password" className={styles.label}>Password</label>
            <input
              id="reg-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 6 characters"
              className={styles.input}
              autoComplete="new-password"
            />
          </div>

          <button
            type="submit"
            disabled={isLoading}
            className={`btn btn-primary ${styles.submitBtn}`}
          >
            {isLoading ? (
              <>
                <div className="spinner" style={{ width: 16, height: 16, borderWidth: 2 }} />
                Creating account...
              </>
            ) : (
              'Create Account'
            )}
          </button>

          <p className={styles.switchText}>
            Already have an account?{' '}
            <Link href="/login" className={styles.switchLink}>Sign in</Link>
          </p>
        </form>
      </div>
    </div>
  );
}
