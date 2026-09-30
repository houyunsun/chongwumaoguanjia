import React, {useEffect, useRef, useState} from 'react';
import {
  AppState,
  NativeModules,
  PermissionsAndroid,
  Platform,
  Text,
  View,
} from 'react-native';
import {
  MediaStream,
  mediaDevices,
  RTCPeerConnection,
  RTCSessionDescription,
  RTCView,
} from 'react-native-webrtc';
import {api, Device, post} from './api';
import {Button, colors, styles} from './ui';

// WebRTC 124 的声明未继承完整的 EventTarget 类型，运行时使用标准事件接口。
type Peer = RTCPeerConnection & {
  addEventListener: (type: string, listener: (event: any) => void) => void;
  removeEventListener: (type: string, listener: (event: any) => void) => void;
};
export async function gatherIce(pc: Peer, timeout = 15000) {
  if (pc.iceGatheringState === 'complete') {
    return;
  }
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => {
      pc.removeEventListener('icegatheringstatechange', listener);
      reject(new Error('ICE 收集超时，请检查网络与 TURN 配置'));
    }, timeout);
    const listener = () => {
      if (pc.iceGatheringState === 'complete') {
        clearTimeout(timer);
        pc.removeEventListener('icegatheringstatechange', listener);
        resolve();
      }
    };
    pc.addEventListener('icegatheringstatechange', listener);
    listener();
  });
}

export default function Video({
  device,
  onClose,
}: {
  device: Device;
  onClose: () => void;
}) {
  const [phase, setPhase] = useState('未连接');
  const [error, setError] = useState('');
  const [remote, setRemote] = useState<MediaStream | null>(null);
  const [local, setLocal] = useState<MediaStream | null>(null);
  const [active, setActive] = useState(false);
  const [muted, setMuted] = useState(false);
  const [cameraOff, setCameraOff] = useState(false);
  const refs = useRef<{
    pc?: Peer;
    stream?: MediaStream;
    sid?: string;
    timer?: ReturnType<typeof setInterval>;
    watchdog?: ReturnType<typeof setTimeout>;
    generation: number;
  }>({generation: 0});
  const mounted = useRef(true);
  const requestingPermissions = useRef(false);

  const stop = async () => {
    const r = refs.current;
    r.generation++;
    if (r.timer) {
      clearInterval(r.timer);
      r.timer = undefined;
    }
    if (r.watchdog) {
      clearTimeout(r.watchdog);
      r.watchdog = undefined;
    }
    r.stream?.getTracks().forEach(t => t.stop());
    r.stream = undefined;
    r.pc?.close();
    r.pc = undefined;
    NativeModules.AudioRoute?.end();
    if (r.sid) {
      const sid = r.sid;
      r.sid = undefined;
      post(`/api/devices/${device.id}/rtc/hangup`, {session_id: sid}).catch(
        () => {},
      );
    }
    if (mounted.current) {
      setLocal(null);
      setRemote(null);
      setActive(false);
      setPhase('已结束');
      setMuted(false);
      setCameraOff(false);
    }
  };

  useEffect(() => {
    const sub = AppState.addEventListener('change', state => {
      if (state !== 'active' && !requestingPermissions.current) {
        stop();
      }
    });
    return () => {
      mounted.current = false;
      sub.remove();
      stop();
    };
    // 每个 Video 实例固定关联一个设备。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const start = async (mode: 'monitor' | 'call') => {
    await stop();
    const generation = refs.current.generation;
    const current = () =>
      mounted.current && generation === refs.current.generation;
    setError('');
    setActive(true);
    setPhase('正在连接…');
    try {
      if (mode === 'call' && Platform.OS === 'android') {
        requestingPermissions.current = true;
        let permissions;
        try {
          permissions = await PermissionsAndroid.requestMultiple([
            PermissionsAndroid.PERMISSIONS.CAMERA,
            PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,
          ]);
        } finally {
          requestingPermissions.current = false;
        }
        if (
          Object.values(permissions).some(
            v => v !== PermissionsAndroid.RESULTS.GRANTED,
          )
        ) {
          throw new Error('视频通话需要相机和麦克风权限，请在系统设置中允许');
        }
        if (AppState.currentState !== 'active') {
          throw new Error('请回到应用前台后重新发起通话');
        }
      }
      if (!current()) {
        return;
      }
      const cfg = await api('/api/rtc/config');
      if (!current()) {
        return;
      }
      const pc = new RTCPeerConnection({iceServers: cfg.iceServers}) as Peer;
      refs.current.pc = pc;
      pc.addEventListener('track', (event: any) => {
        if (current() && event.streams[0]) {
          setRemote(event.streams[0]);
        }
      });
      pc.addEventListener('connectionstatechange', () => {
        if (!current()) {
          return;
        }
        if (pc.connectionState === 'connected') {
          setPhase(mode === 'call' ? '双向通话中' : '实时监控中');
          if (refs.current.watchdog) {
            clearTimeout(refs.current.watchdog);
          }
        }
        if (pc.connectionState === 'failed') {
          setError('视频连接失败，请检查 TURN、网络防火墙与机器人');
          stop();
        }
        if (pc.connectionState === 'disconnected') {
          setPhase('连接中断，正在恢复…');
        }
      });
      if (mode === 'call') {
        const stream = await mediaDevices.getUserMedia({
          audio: true,
          video: {facingMode: 'user', width: 640, height: 480, frameRate: 15},
        });
        if (!current()) {
          stream.getTracks().forEach(t => t.stop());
          return;
        }
        refs.current.stream = stream;
        setLocal(stream);
        stream.getTracks().forEach(t => pc.addTrack(t, stream));
      } else {
        pc.addTransceiver('video', {direction: 'recvonly'});
        pc.addTransceiver('audio', {direction: 'recvonly'});
      }
      NativeModules.AudioRoute?.begin();
      const offer = await pc.createOffer({});
      await pc.setLocalDescription(offer);
      await gatherIce(pc);
      if (!current()) {
        return;
      }
      const answer = await post(`/api/devices/${device.id}/rtc/offer`, {
        sdp: pc.localDescription?.sdp,
        type: 'offer',
        mode,
      });
      if (!current()) {
        post(`/api/devices/${device.id}/rtc/hangup`, {
          session_id: answer.session_id,
        }).catch(() => {});
        return;
      }
      refs.current.sid = answer.session_id;
      await pc.setRemoteDescription(
        new RTCSessionDescription({type: 'answer', sdp: answer.sdp}),
      );
      refs.current.timer = setInterval(() => {
        post(`/api/devices/${device.id}/rtc/keepalive`, {
          session_id: answer.session_id,
        }).catch(() => {
          if (current()) {
            setError('通话会话已断开');
            stop();
          }
        });
      }, 15000);
      refs.current.watchdog = setTimeout(() => {
        if (current() && pc.connectionState !== 'connected') {
          setError('媒体连接超时，请检查 TURN 与机器人网络');
          stop();
        }
      }, 20000);
    } catch (e: any) {
      if (current()) {
        setError(e.message);
        await stop();
      }
    }
  };

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>{device.name} · 音视频</Text>
      <Text style={[styles.text, {marginBottom: 12}]}>{phase}</Text>
      <View
        style={{
          height: 240,
          backgroundColor: '#17251d',
          borderRadius: 8,
          overflow: 'hidden',
        }}>
        {remote ? (
          <RTCView
            streamURL={remote.toURL()}
            objectFit="contain"
            style={{flex: 1}}
          />
        ) : (
          <View
            style={{flex: 1, alignItems: 'center', justifyContent: 'center'}}>
            <Text style={{color: '#dce8df'}}>等待机器人视频</Text>
          </View>
        )}
      </View>
      {local && (
        <View
          style={{
            height: 130,
            width: 170,
            backgroundColor: colors.ink,
            marginVertical: 10,
          }}>
          <RTCView
            streamURL={local.toURL()}
            objectFit="cover"
            mirror
            zOrder={1}
            style={{flex: 1}}
          />
        </View>
      )}
      {!!error && <Text style={[styles.error, {marginTop: 10}]}>{error}</Text>}
      {!active ? (
        <>
          <Button title="开始实时监控" onPress={() => start('monitor')} />
          <Button
            title="开始双向音视频通话"
            onPress={() => start('call')}
            secondary
          />
        </>
      ) : (
        <>
          {local && (
            <View style={styles.row}>
              <Button
                title={muted ? '开启麦克风' : '静音'}
                secondary
                onPress={() => {
                  local.getAudioTracks().forEach(t => {
                    t.enabled = muted;
                  });
                  setMuted(!muted);
                }}
              />
              <Button
                title={cameraOff ? '开启相机' : '关闭相机'}
                secondary
                onPress={() => {
                  local.getVideoTracks().forEach(t => {
                    t.enabled = cameraOff;
                  });
                  setCameraOff(!cameraOff);
                }}
              />
              <Button
                title="切换相机"
                secondary
                onPress={() => {
                  local.getVideoTracks().forEach(t => t._switchCamera());
                }}
              />
            </View>
          )}
          <Button title="结束连接" onPress={stop} danger />
        </>
      )}
      <Button
        title="返回监控页面"
        onPress={async () => {
          await stop();
          onClose();
        }}
        secondary
      />
      <Text style={styles.muted}>
        模拟端发送动态演示画面与测试音，并接收手机音视频。真机音频输出和显示设备需在代理配置。
      </Text>
    </View>
  );
}
