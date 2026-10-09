import {beforeEach, expect, jest, test} from '@jest/globals';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as session from '../src/api';

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);
jest.mock('react-native-keychain', () => ({
  setGenericPassword: jest.fn<() => Promise<boolean>>().mockResolvedValue(true),
  getGenericPassword: jest.fn<() => Promise<boolean>>().mockResolvedValue(false),
  resetGenericPassword: jest.fn<() => Promise<boolean>>().mockResolvedValue(true),
}));

const fetchMock = jest.fn<(input: any, options: any) => Promise<any>>();
(global as any).fetch = fetchMock;
const reply = (data: unknown, status = 200) =>
  Promise.resolve({ok: status < 400, status, json: async () => data});

beforeEach(async () => {
  fetchMock.mockReset();
  await session.logout();
  await AsyncStorage.clear();
  await session.saveServer('https://cat.yhsun.cn');
});

test('生产服务器强制 HTTPS，拒绝路径和用户信息混入地址', async () => {
  await expect(session.saveServer('http://example.com')).rejects.toThrow(
    'HTTPS',
  );
  await expect(
    session.saveServer('https://name:password@example.com'),
  ).rejects.toThrow('HTTPS');
  await expect(session.saveServer('https://example.com/api')).rejects.toThrow(
    'HTTPS',
  );
  await session.saveServer('http://10.0.2.2:8000');
  expect(session.server).toBe('http://10.0.2.2:8000');
});

test('认证 JSON 请求与照片表单正确区分 Content-Type', async () => {
  await session.saveSession('user-token', 'alice');
  fetchMock.mockImplementation(() => reply({ok: true}));
  await session.post('/api/devices', {name: 'robot'});
  expect(fetchMock.mock.calls[0][1].headers).toMatchObject({
    Authorization: 'Bearer user-token',
    'Content-Type': 'application/json',
  });
  const form = new FormData();
  form.append('file', 'test');
  await session.api('/api/cats/1/photos', {method: 'POST', body: form});
  expect(fetchMock.mock.calls[1][1].headers['Content-Type']).toBeUndefined();
});

test('允许指定树莓派局域网地址，拒绝其他 HTTP 地址及伪装主机', async () => {
  await session.saveServer('http://10.183.1.105:8000');
  expect(session.server).toBe('http://10.183.1.105:8000');
  await session.saveServer('http://pitest.local:8000');
  expect(session.server).toBe('http://pitest.local:8000');
  for (const address of [
    'http://10.183.1.106:8000',
    'http://pitest.local.example.com:8000',
    'http://name:password@pitest.local:8000',
    'http://pitest.local:8000/api',
  ]) {
    await expect(session.saveServer(address)).rejects.toThrow('HTTPS');
  }
});

test('旧账户请求的迟到 401 不会使新账户退出', async () => {
  const expired = jest.fn();
  session.setExpiredHandler(expired);
  await session.saveSession('old-token', 'alice');
  let resolve: (v: any) => void = () => {};
  fetchMock.mockReturnValue(
    new Promise(r => {
      resolve = r;
    }),
  );
  const pending = session.api('/api/me');
  await session.saveSession('new-token', 'bob');
  resolve({ok: false, status: 401, json: async () => ({detail: 'expired'})});
  await expect(pending).rejects.toThrow('expired');
  expect(expired).not.toHaveBeenCalled();
});

test('当前登录过期会通知重新登录，验证失败显示原因', async () => {
  const expired = jest.fn();
  session.setExpiredHandler(expired);
  await session.saveSession('current-token', 'alice');
  fetchMock.mockImplementation(() => reply({detail: '登录已过期'}, 401));
  await expect(session.api('/api/me')).rejects.toThrow('登录已过期');
  expect(expired).toHaveBeenCalledTimes(1);
  fetchMock.mockImplementation(() =>
    reply({detail: [{loc: ['body', 'birthday'], msg: '日期无效'}]}, 422),
  );
  await expect(session.post('/api/cats', {})).rejects.toThrow(
    'birthday: 日期无效',
  );
});
