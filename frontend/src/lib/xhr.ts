/**
 * Raw XMLHttpRequest wrapper — NO fetch, NO axios.
 *
 * The assignment explicitly requires using raw XMLHttpRequest to demonstrate
 * understanding of HTTP request lifecycle, async patterns, progress/abort/timeout/error
 * events directly. Modern libraries hide all of this.
 *
 * This wrapper exposes the full XHR lifecycle while providing a clean Promise-based API.
 */

export interface XHROptions {
  method: 'GET' | 'POST' | 'PUT' | 'DELETE' | 'PATCH';
  url: string;
  headers?: Record<string, string>;
  body?: any;
  timeout?: number;
  onProgress?: (loaded: number, total: number) => void;
  onUploadProgress?: (loaded: number, total: number) => void;
  signal?: AbortSignal;
}

export interface XHRResponse<T = any> {
  status: number;
  statusText: string;
  data: T;
  headers: Record<string, string>;
}

export class XHRError extends Error {
  status: number;
  data: any;

  constructor(message: string, status: number, data?: any) {
    super(message);
    this.name = 'XHRError';
    this.status = status;
    this.data = data;
  }
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/**
 * Get the stored auth token.
 */
function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem('hemut_token');
}

/**
 * Make an HTTP request using raw XMLHttpRequest.
 */
export function request<T = any>(options: XHROptions): Promise<XHRResponse<T>> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();

    // Build full URL
    const url = options.url.startsWith('http')
      ? options.url
      : `${API_BASE}${options.url}`;

    // Open connection (async = true)
    xhr.open(options.method, url, true);

    // Set default headers
    xhr.setRequestHeader('Content-Type', 'application/json');

    // Set auth token if available
    const token = getToken();
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    }

    // Set custom headers
    if (options.headers) {
      Object.entries(options.headers).forEach(([key, value]) => {
        xhr.setRequestHeader(key, value);
      });
    }

    // Set timeout
    if (options.timeout) {
      xhr.timeout = options.timeout;
    } else {
      xhr.timeout = 30000; // 30s default
    }

    // ── Lifecycle Events ──────────────────────────────────────────

    // Success handler
    xhr.onload = () => {
      let data: T;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = xhr.responseText as any;
      }

      // Parse response headers
      const headerStr = xhr.getAllResponseHeaders();
      const headers: Record<string, string> = {};
      headerStr.split('\r\n').forEach((line) => {
        const parts = line.split(': ');
        if (parts[0]) {
          headers[parts[0].toLowerCase()] = parts.slice(1).join(': ');
        }
      });

      if (xhr.status >= 200 && xhr.status < 300) {
        resolve({ status: xhr.status, statusText: xhr.statusText, data, headers });
      } else {
        const errorDetail = typeof data === 'object' && data !== null
          ? (data as any).detail || JSON.stringify(data)
          : String(data);
        reject(new XHRError(errorDetail, xhr.status, data));
      }
    };

    // Network error handler
    xhr.onerror = () => {
      reject(new XHRError('Network error — unable to reach server', 0));
    };

    // Timeout handler
    xhr.ontimeout = () => {
      reject(new XHRError('Request timed out', 408));
    };

    // Abort handler
    xhr.onabort = () => {
      reject(new XHRError('Request aborted', 0));
    };

    // Download progress
    if (options.onProgress) {
      xhr.onprogress = (event: ProgressEvent) => {
        if (event.lengthComputable) {
          options.onProgress!(event.loaded, event.total);
        }
      };
    }

    // Upload progress
    if (options.onUploadProgress) {
      xhr.upload.onprogress = (event: ProgressEvent) => {
        if (event.lengthComputable) {
          options.onUploadProgress!(event.loaded, event.total);
        }
      };
    }

    // AbortSignal support
    if (options.signal) {
      options.signal.addEventListener('abort', () => {
        xhr.abort();
      });
    }

    // ── Send ──────────────────────────────────────────────────────

    if (options.body) {
      xhr.send(typeof options.body === 'string' ? options.body : JSON.stringify(options.body));
    } else {
      xhr.send();
    }
  });
}

// ── Convenience Methods ────────────────────────────────────────────────

export const api = {
  get: <T = any>(url: string, options?: Partial<XHROptions>) =>
    request<T>({ method: 'GET', url, ...options }),

  post: <T = any>(url: string, body?: any, options?: Partial<XHROptions>) =>
    request<T>({ method: 'POST', url, body, ...options }),

  put: <T = any>(url: string, body?: any, options?: Partial<XHROptions>) =>
    request<T>({ method: 'PUT', url, body, ...options }),

  delete: <T = any>(url: string, options?: Partial<XHROptions>) =>
    request<T>({ method: 'DELETE', url, ...options }),
};
