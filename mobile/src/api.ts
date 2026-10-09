import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Keychain from 'react-native-keychain';

export let server = 'http://10.183.1.105:8000';
export let token = '';
let onExpired = () => {};
export const setExpiredHandler = (handler: () => void) => {
  onExpired = handler;
};

export async function restoreSession() {
  server = (await AsyncStorage.getItem('server')) || server;
  const value = await Keychain.getGenericPassword({
    service: 'catbutler.session',
  });
  if (value) {
    token = value.password;
  }
  return !!token;
}
export async function saveServer(value: string) {
  const v = value.trim().replace(/\/+$/, '');
  if (
    !/^https:\/\/[A-Za-z0-9.-]+(?::\d+)?$/.test(v) &&
    !/^http:\/\/(10\.0\.2\.2|localhost|127\.0\.0\.1|10\.183\.1\.105|pitest\.local)(?::\d+)?$/.test(v)
  ) {
    throw new Error(
      '请输入 HTTPS 域名，或树莓派地址 http://10.183.1.105:8000 / http://pitest.local:8000',
    );
  }
  server = v;
  await AsyncStorage.setItem('server', v);
}
export async function saveSession(value: string, username: string) {
  await Keychain.setGenericPassword(username, value, {
    service: 'catbutler.session',
  });
  token = value;
}
export async function logout() {
  token = '';
  await Keychain.resetGenericPassword({service: 'catbutler.session'});
}

export async function api<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const controller = new AbortController();
  const requestToken = token;
  const timer = setTimeout(() => controller.abort(), 40000);
  try {
    const isForm = options.body instanceof FormData;
    const headers: Record<string, string> = {Accept: 'application/json'};
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    if (options.body && !isForm) {
      headers['Content-Type'] = 'application/json';
    }
    const response = await fetch(server + path, {
      ...options,
      headers: {...headers, ...options.headers},
      signal: controller.signal,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 401 && token && token === requestToken) {
        onExpired();
      }
      const reason =
        typeof data.detail === 'string'
          ? data.detail
          : Array.isArray(data.detail)
          ? data.detail
              .map((e: any) => `${e.loc.slice(1).join('.')}: ${e.msg}`)
              .join('\n')
          : `服务器请求失败 (${response.status})`;
      throw new Error(reason);
    }
    return data as T;
  } catch (e: any) {
    if (e.name === 'AbortError') {
      throw new Error('请求超时，请检查服务器与网络连接');
    }
    if (e.message === 'Network request failed') {
      throw new Error('无法连接服务器，请检查域名、HTTPS 证书与后端部署');
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
export const post = <T = any>(path: string, body: any = {}) =>
  api<T>(path, {method: 'POST', body: JSON.stringify(body)});
export const photoSource = (id: string) => ({
  uri: `${server}/api/photos/${id}`,
  headers: {Authorization: `Bearer ${token}`},
});
export type Cat = {
  id: number;
  number: number;
  name: string;
  birthday: string | null;
  sex: string;
  neutered: boolean;
  weight_kg: number | null;
  notes: string;
  demo: boolean;
  photos: string[];
  photo_count: number;
};
export type Device = {
  id: string;
  name: string;
  online: boolean;
  rtc_online: boolean;
  last_seen: string | null;
  status: {mode?: string; litter_level?: number; cat_present?: boolean};
};
export type Source = 'real' | 'mock';
export type Day = {
  day: string;
  visits: number;
  total_s: number;
  average_s: number | null;
  clump_g: number | null;
  complete: boolean;
  alerts: any[];
};
export type HealthReport = {
  days: Day[];
  alerts: any[];
  baseline_days: number;
  baseline_ready: boolean;
  notice: string;
};
