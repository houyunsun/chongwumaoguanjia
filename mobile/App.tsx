import React, {useCallback, useEffect, useRef, useState} from 'react';
import {
  ActivityIndicator,
  Alert,
  AppState,
  BackHandler,
  Image,
  KeyboardAvoidingView,
  Modal,
  PermissionsAndroid,
  Platform,
  Pressable,
  RefreshControl,
  SafeAreaView,
  ScrollView,
  StatusBar,
  Text,
  View,
} from 'react-native';
import {launchCamera, launchImageLibrary} from 'react-native-image-picker';
import {
  api,
  Cat,
  Device,
  HealthReport,
  logout,
  photoSource,
  post,
  restoreSession,
  saveServer,
  saveSession,
  server,
  setExpiredHandler,
  Source,
  token,
} from './src/api';
import Chart from './src/Chart';
import Video from './src/Video';
import {Button, Chips, colors, Field, SourcePicker, styles} from './src/ui';

const timeText = (v: string) =>
  new Date(v).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'});
const showError = (e: any) => Alert.alert('操作失败', e.message);

function Login({onLogin}: {onLogin: () => void}) {
  const [mode, setMode] = useState('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [base, setBase] = useState(server);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async () => {
    setBusy(true);
    setError('');
    try {
      if (username.trim().length < 3 || password.length < 8) {
        throw new Error('用户名至少 3 个字符，密码至少 8 个字符');
      }
      const r = await post(`/api/auth/${mode}`, {
        username: username.trim(),
        password,
      });
      await saveSession(r.token, r.user.username);
      setPassword('');
      onLogin();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <KeyboardAvoidingView
      style={styles.page}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView
        contentContainerStyle={[styles.scroll, {paddingTop: 60}]}
        keyboardShouldPersistTaps="handled">
        <Text style={[styles.title, {fontSize: 30}]}>猫咪管家</Text>
        <Text style={styles.subtitle}>多猫档案 · 健康观察 · 机器人监控</Text>
        <View style={styles.card}>
          <Chips
            items={[
              {label: '登录', value: 'login'},
              {label: '注册', value: 'register'},
            ]}
            value={mode}
            onChange={v => {
              setMode(v);
              setError('');
            }}
          />
          <Field
            label="用户名"
            value={username}
            onChange={setUsername}
            placeholder="至少 3 个字符"
          />
          <Field
            label="密码"
            value={password}
            onChange={setPassword}
            placeholder="至少 8 个字符"
            secure
          />
          {!!error && (
            <Text accessibilityRole="alert" style={styles.error}>
              {error}
            </Text>
          )}
          <Button
            title={mode === 'login' ? '登录' : '注册并登录'}
            onPress={submit}
            busy={busy}
          />
          <Text style={[styles.muted, {marginTop: 12}]}>服务器：{server}</Text>
          <Button
            title="设置服务器地址"
            secondary
            onPress={() => setEditing(!editing)}
          />
          {editing && (
            <>
              <Field
                label="服务器地址"
                value={base}
                onChange={setBase}
                placeholder="https://cat.yhsun.cn"
              />
              <Button
                title="保存地址"
                secondary
                onPress={async () => {
                  try {
                    await saveServer(base);
                    setEditing(false);
                    setError('');
                  } catch (e: any) {
                    setError(e.message);
                  }
                }}
              />
            </>
          )}
        </View>
        <Text style={styles.muted}>
          首次使用请先部署后端。登录后创建设备，再生成模拟数据体验功能。
        </Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

function CatForm({
  cat,
  close,
  saved,
}: {
  cat: Cat | null;
  close: () => void;
  saved: () => void;
}) {
  const [name, setName] = useState(cat?.name || '');
  const [birth, setBirth] = useState(cat?.birthday || '');
  const [sex, setSex] = useState(cat?.sex || 'unknown');
  const [neutered, setNeutered] = useState(cat?.neutered || false);
  const [weight, setWeight] = useState(cat?.weight_kg?.toString() || '');
  const [notes, setNotes] = useState(cat?.notes || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async () => {
    setBusy(true);
    setError('');
    try {
      if (!name.trim()) {
        throw new Error('请填写猫咪名字');
      }
      if (birth && !/^\d{4}-\d{2}-\d{2}$/.test(birth)) {
        throw new Error('出生日期格式为 YYYY-MM-DD');
      }
      if (weight && (!Number.isFinite(Number(weight)) || Number(weight) <= 0)) {
        throw new Error('体重必须大于零');
      }
      await api(cat ? `/api/cats/${cat.id}` : '/api/cats', {
        method: cat ? 'PUT' : 'POST',
        body: JSON.stringify({
          name: name.trim(),
          birthday: birth || null,
          sex,
          neutered,
          weight_kg: weight ? Number(weight) : null,
          notes,
        }),
      });
      saved();
      close();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal visible animationType="slide" onRequestClose={close}>
      <SafeAreaView style={styles.page}>
        <ScrollView
          contentContainerStyle={styles.scroll}
          keyboardShouldPersistTaps="handled">
          <Text style={styles.title}>
            {cat ? `编辑猫 #${cat.number}` : '新增猫咪档案'}
          </Text>
          <Text style={styles.subtitle}>
            编号依次分配，归档后不会重复使用。
          </Text>
          <Field label="名字" value={name} onChange={setName} />
          <Field
            label="出生日期（选填）"
            value={birth}
            onChange={setBirth}
            placeholder="YYYY-MM-DD"
          />
          <Text style={styles.label}>性别</Text>
          <Chips
            items={[
              {label: '未知', value: 'unknown'},
              {label: '公猫', value: 'male'},
              {label: '母猫', value: 'female'},
            ]}
            value={sex}
            onChange={setSex}
          />
          <Text style={styles.label}>绝育状态</Text>
          <Chips
            items={[
              {label: '未绝育', value: 'no'},
              {label: '已绝育', value: 'yes'},
            ]}
            value={neutered ? 'yes' : 'no'}
            onChange={v => setNeutered(v === 'yes')}
          />
          <Field
            label="体重（kg，选填）"
            value={weight}
            onChange={setWeight}
            numeric
          />
          <Field
            label="备注"
            value={notes}
            onChange={setNotes}
            multiline
            placeholder="品种、病史、饮食等"
          />
          {!!error && <Text style={styles.error}>{error}</Text>}
          <Button title="保存档案" busy={busy} onPress={submit} />
          <Button title="取消" secondary onPress={close} />
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

function CatDetail({
  cat,
  source,
  setSource,
  back,
  edit,
  reload,
}: {
  cat: Cat;
  source: Source;
  setSource: (s: Source) => void;
  back: () => void;
  edit: () => void;
  reload: () => void;
}) {
  const [report, setReport] = useState<HealthReport | null>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [period, setPeriod] = useState('30');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [upload, setUpload] = useState('');
  const requestNumber = useRef(0);
  const detailAlive = useRef(true);
  const load = useCallback(async () => {
    const num = ++requestNumber.current;
    setBusy(true);
    setError('');
    try {
      const [r, es] = await Promise.all([
        api<HealthReport>(
          `/api/cats/${cat.id}/health?source=${source}&days=${period}`,
        ),
        api(`/api/cats/${cat.id}/events?source=${source}`),
      ]);
      if (num === requestNumber.current && detailAlive.current) {
        setReport(r);
        setEvents(es);
      }
    } catch (e: any) {
      if (num === requestNumber.current && detailAlive.current) {
        setError(e.message);
      }
    } finally {
      if (num === requestNumber.current && detailAlive.current) {
        setBusy(false);
      }
    }
  }, [cat.id, source, period]);
  useEffect(() => {
    detailAlive.current = true;
    setReport(null);
    load();
    return () => {
      detailAlive.current = false;
    };
  }, [load]);
  const addPhoto = async (camera: boolean) => {
    try {
      if (
        camera &&
        Platform.OS === 'android' &&
        (await PermissionsAndroid.request(
          PermissionsAndroid.PERMISSIONS.CAMERA,
        )) !== PermissionsAndroid.RESULTS.GRANTED
      ) {
        throw new Error('请允许相机权限，或改为相册上传');
      }
      const picker = camera
        ? await launchCamera({
            mediaType: 'photo',
            maxWidth: 1280,
            maxHeight: 1280,
            quality: 0.8,
          })
        : await launchImageLibrary({
            mediaType: 'photo',
            selectionLimit: 10,
            maxWidth: 1280,
            maxHeight: 1280,
            quality: 0.8,
          });
      if (picker.didCancel) {
        return;
      }
      if (picker.errorCode) {
        throw new Error(picker.errorMessage || '无法选择照片');
      }
      let successes = 0;
      const failures: string[] = [];
      const assets = picker.assets || [];
      for (let i = 0; i < assets.length; i++) {
        setUpload(`正在上传 ${i + 1}/${assets.length}…`);
        const asset = assets[i];
        if (!asset.uri) {
          continue;
        }
        const form = new FormData();
        form.append('file', {
          uri: asset.uri,
          type: asset.type || 'image/jpeg',
          name: asset.fileName || `cat-${i}.jpg`,
        } as any);
        try {
          await api(`/api/cats/${cat.id}/photos`, {method: 'POST', body: form});
          successes++;
        } catch (e: any) {
          failures.push(e.message);
        }
      }
      reload();
      Alert.alert(
        '照片上传',
        `成功 ${successes} 张${
          failures.length ? `\n失败 ${failures.length} 张：${failures[0]}` : ''
        }`,
      );
    } catch (e) {
      showError(e);
    } finally {
      setUpload('');
    }
  };
  const latest = report?.days[report.days.length - 1];
  return (
    <ScrollView
      contentContainerStyle={styles.scroll}
      refreshControl={<RefreshControl refreshing={busy} onRefresh={load} />}>
      <Button title="‹ 返回猫咪列表" secondary onPress={back} />
      <Text style={styles.title}>
        #{cat.number} · {cat.name}
      </Text>
      <Text style={styles.subtitle}>
        {cat.demo ? '模拟档案 · ' : ''}
        {cat.sex === 'male'
          ? '公猫'
          : cat.sex === 'female'
          ? '母猫'
          : '性别未知'}{' '}
        · {cat.neutered ? '已绝育' : '未绝育'} ·{' '}
        {cat.weight_kg ? `${cat.weight_kg} kg` : '体重未设置'}
      </Text>
      <Button title="编辑档案" secondary onPress={edit} />
      {!!cat.notes && (
        <Text style={[styles.text, {marginBottom: 15}]}>{cat.notes}</Text>
      )}
      <View style={styles.card}>
        <Text style={styles.heading}>猫咪参考照片 · {cat.photo_count}/50</Text>
        <Text style={styles.muted}>
          建议上传 10–20
          张清晰正面照片，覆盖不同光照和轻微角度变化，每张只含一只猫。侧脸和相似毛色需真机验证。
        </Text>
        <View style={[styles.row, {marginVertical: 12}]}>
          {cat.photos.map(pid => (
            <Pressable
              key={pid}
              accessibilityLabel="长按删除参考照片"
              onLongPress={() =>
                Alert.alert('删除照片', '删除此猫脸参考照片？', [
                  {text: '取消'},
                  {
                    text: '删除',
                    style: 'destructive',
                    onPress: async () => {
                      try {
                        await api(`/api/photos/${pid}`, {method: 'DELETE'});
                        reload();
                      } catch (e) {
                        showError(e);
                      }
                    },
                  },
                ])
              }>
              <Image
                source={photoSource(pid)}
                style={{width: 86, height: 86, borderRadius: 8}}
              />
            </Pressable>
          ))}
        </View>
        {upload ? (
          <Text style={styles.text}>{upload}</Text>
        ) : (
          <View style={styles.row}>
            <Button title="拍照上传" onPress={() => addPhoto(true)} />
            <Button
              title="从相册上传"
              secondary
              onPress={() => addPhoto(false)}
            />
          </View>
        )}
      </View>
      <SourcePicker source={source} setSource={setSource} />
      <Chips
        value={period}
        onChange={setPeriod}
        items={[
          {label: '7 天', value: '7'},
          {label: '30 天', value: '30'},
          {label: '90 天', value: '90'},
        ]}
      />
      {!!error && <Text style={styles.error}>{error}</Text>}
      {latest && (
        <View style={styles.card}>
          <Text style={styles.heading}>
            今日 · {source === 'mock' ? '模拟' : '真实'}
          </Text>
          <Text style={styles.text}>
            如厕 {latest.visits} 次 · 平均停留 {latest.average_s ?? '—'} 秒
          </Text>
          <Text style={styles.text}>结团总重量 {latest.clump_g ?? '—'} 克</Text>
          <Text style={styles.muted}>当日尚未结束；缺失重量以“—”显示。</Text>
        </View>
      )}
      {report && (
        <>
          <Chart days={report.days} />
          <View style={styles.card}>
            <Text style={styles.heading}>基线与参考范围</Text>
            <Text style={styles.text}>
              {report.baseline_ready ? '已具备个体基线数据' : '个体基线采集中'}{' '}
              · 有效完整监测 {report.baseline_days} 天
            </Text>
            <Text style={styles.muted}>
              每日访问 1–7 次；每日总停留 8–452 秒；每日平均单次停留 4.67–132
              秒。至少 14 个有效日建立个体基线。
            </Text>
            <Text style={styles.muted}>{report.notice}</Text>
          </View>
          <View style={styles.card}>
            <Text style={styles.heading}>健康提醒</Text>
            {report.alerts.length ? (
              [...report.alerts]
                .reverse()
                .slice(0, 20)
                .map(a => (
                  <View
                    key={a.key}
                    style={{
                      paddingVertical: 10,
                      borderBottomWidth: 1,
                      borderColor: colors.line,
                    }}>
                    <Text style={[styles.text, {color: colors.amber}]}>
                      {a.day} · {a.message}
                    </Text>
                    <Text style={styles.muted}>
                      测量值：{a.value} ·{' '}
                      {a.rule === 'paper' ? '论文参考范围' : '个体变化规则'}
                      {a.acknowledged ? ' · 已查看' : ''}
                    </Text>
                    {!a.acknowledged && (
                      <Button
                        title="标记已查看"
                        secondary
                        onPress={async () => {
                          try {
                            await post('/api/alerts/acknowledge', {key: a.key});
                            load();
                          } catch (e) {
                            showError(e);
                          }
                        }}
                      />
                    )}
                  </View>
                ))
            ) : (
              <Text style={styles.muted}>
                未触发规则。监测不完整不代表健康正常。
              </Text>
            )}
          </View>
        </>
      )}
      <View style={styles.card}>
        <Text style={styles.heading}>最近如厕记录</Text>
        {events.length ? (
          events.slice(0, 20).map(e => (
            <View
              key={e.id}
              style={{
                paddingVertical: 9,
                borderBottomWidth: 1,
                borderColor: colors.line,
              }}>
              <Text style={styles.text}>{timeText(e.started_at)}</Text>
              <Text style={styles.muted}>
                停留 {Math.round(e.duration_s)} 秒 · 结团 {e.clump_g ?? '缺失'}{' '}
                克 · {e.quality === 'valid' ? '有效' : '待核对'}
              </Text>
            </View>
          ))
        ) : (
          <Text style={styles.muted}>暂无此来源的记录</Text>
        )}
      </View>
      <Button
        title="归档此猫咪"
        danger
        onPress={() =>
          Alert.alert('归档猫咪', '档案将隐藏，历史记录保留。', [
            {text: '取消'},
            {
              text: '归档',
              style: 'destructive',
              onPress: async () => {
                try {
                  await api(`/api/cats/${cat.id}`, {method: 'DELETE'});
                  back();
                  reload();
                } catch (e) {
                  showError(e);
                }
              },
            },
          ])
        }
      />
    </ScrollView>
  );
}

function DevicePage({
  devices,
  source,
  setSource,
  refresh,
}: {
  devices: Device[];
  source: Source;
  setSource: (s: Source) => void;
  refresh: () => void;
}) {
  const [name, setName] = useState('猫咪管家机器人');
  const [busy, setBusy] = useState(false);
  const [pairing, setPairing] = useState<{id: string; token: string} | null>(
    null,
  );
  const [summaries, setSummaries] = useState<Record<string, any>>({});
  useEffect(() => {
    let alive = true;
    Promise.all(
      devices.map(async d => [
        d.id,
        await api(`/api/devices/${d.id}/summary?source=${source}`),
      ]),
    )
      .then(xs => {
        if (alive) {
          setSummaries(Object.fromEntries(xs));
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [devices, source]);
  const create = async () => {
    setBusy(true);
    try {
      const r = await post('/api/devices', {name});
      setPairing({id: r.device.id, token: r.device_token});
      refresh();
    } catch (e) {
      showError(e);
    } finally {
      setBusy(false);
    }
  };
  const connectLocal = async () => {
    setBusy(true);
    try {
      await post('/api/local/connect');
      refresh();
      Alert.alert('已连接树莓派', '机器人正在接入摄像头与麦克风，设备状态将自动更新。');
    } catch (e) {
      showError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <ScrollView contentContainerStyle={styles.scroll}>
      <Text style={styles.title}>机器人设备</Text>
      <Text style={styles.subtitle}>每台设备使用独立连接密钥。</Text>
      {/^http:\/\/(10\.183\.1\.105|pitest\.local)(?::\d+)?$/.test(server) && (
        <Button title="连接本机树莓派摄像头" busy={busy} onPress={connectLocal} />
      )}
      <SourcePicker source={source} setSource={setSource} />
      {devices.map(d => (
        <View style={styles.card} key={d.id}>
          <Text style={styles.heading}>{d.name}</Text>
          <Text style={styles.text}>
            {d.online ? '在线' : '离线'} · 通话端
            {d.rtc_online ? '已连接' : '未连接'}
            {d.status.mode
              ? ` · ${d.status.mode === 'mock' ? '模拟端' : '真机'}`
              : ''}
          </Text>
          <Text selectable style={styles.muted}>
            设备 ID：{d.id}
          </Text>
          <Text style={styles.muted}>
            上次连接：{d.last_seen ? timeText(d.last_seen) : '尚未连接'}
          </Text>
          <Text style={[styles.text, {marginTop: 12}]}>
            今日铲砂 {summaries[d.id]?.scoops_today ?? '—'} 次 · 未确认访问{' '}
            {summaries[d.id]?.unknown_visits_today ?? '—'} 次
          </Text>
          <Button
            title="生成 22 天演示数据"
            secondary
            onPress={async () => {
              try {
                await post(`/api/devices/${d.id}/mock/seed`);
                setSource('mock');
                refresh();
                Alert.alert(
                  '演示数据已生成',
                  '没有猫档案时会创建两只演示猫。模拟数据不参与真实基线；视频需启动模拟端。',
                );
              } catch (e) {
                showError(e);
              }
            }}
          />
          {d.status.mode === 'mock' && (
            <View style={styles.row}>
              {['scoop', 'stop'].map(action => (
                <Button
                  key={action}
                  title={action === 'scoop' ? '模拟铲砂' : '模拟停止'}
                  secondary={action === 'stop'}
                  disabled={!d.online}
                  onPress={async () => {
                    try {
                      await post(`/api/devices/${d.id}/commands`, {action});
                      refresh();
                    } catch (e) {
                      showError(e);
                    }
                  }}
                />
              ))}
            </View>
          )}
          {summaries[d.id]?.commands?.slice(0, 3).map((c: any) => (
            <Text key={c.id} style={styles.muted}>
              {c.action === 'scoop' ? '铲砂' : '停止'} ·{' '}
              {
                (
                  {
                    pending: '等待处理',
                    completed: '完成',
                    rejected: '被拒绝',
                    failed: '失败',
                    expired: '过期',
                  } as any
                )[c.status]
              }{' '}
              {c.result}
            </Text>
          ))}
          <Button
            title="重置设备密钥"
            secondary
            onPress={() =>
              Alert.alert('重置密钥', '旧密钥失效，需要重新配置机器人代理。', [
                {text: '取消'},
                {
                  text: '重置',
                  onPress: async () => {
                    try {
                      const r = await post(`/api/devices/${d.id}/rotate-token`);
                      setPairing({id: d.id, token: r.device_token});
                      refresh();
                    } catch (e) {
                      showError(e);
                    }
                  },
                },
              ])
            }
          />
        </View>
      ))}
      <View style={styles.card}>
        <Text style={styles.heading}>添加机器人</Text>
        <Field label="设备名称" value={name} onChange={setName} />
        <Button title="创建设备并获取密钥" busy={busy} onPress={create} />
      </View>
      <Modal
        visible={!!pairing}
        transparent
        animationType="fade"
        onRequestClose={() => setPairing(null)}>
        <View
          style={{
            flex: 1,
            justifyContent: 'center',
            padding: 22,
            backgroundColor: '#0008',
          }}>
          <View style={styles.card}>
            <Text style={styles.heading}>保存设备连接信息</Text>
            <Text style={styles.muted}>
              长按复制，写入机器人 .env。密钥仅此次显示，请妥善保存。
            </Text>
            <Text selectable style={[styles.text, {marginTop: 12}]}>
              DEVICE_ID={pairing?.id}
            </Text>
            <Text selectable style={[styles.text, {marginVertical: 12}]}>
              DEVICE_TOKEN={pairing?.token}
            </Text>
            <Text style={styles.muted}>API_BASE={server}</Text>
            <Button title="已保存，关闭" onPress={() => setPairing(null)} />
          </View>
        </View>
      </Modal>
    </ScrollView>
  );
}

function Monitor({devices}: {devices: Device[]}) {
  const [id, setId] = useState(devices[0]?.id || '');
  const [tick, setTick] = useState(Date.now());
  const [failed, setFailed] = useState(false);
  const [recognition, setRecognition] = useState<any>(null);
  const [video, setVideo] = useState(false);
  const selected = devices.find(d => d.id === id) || devices[0];
  useEffect(() => {
    if (!selected || video) {
      return;
    }
    let alive = true;
    const poll = () => {
      if (AppState.currentState !== 'active') {
        return;
      }
      setTick(Date.now());
      api(`/api/devices/${selected.id}/recognition`)
        .then(r => {
          if (alive) {
            setRecognition(r);
          }
        })
        .catch(() => {});
    };
    poll();
    const timer = setInterval(poll, 3000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [selected, video]);
  useEffect(() => {
    setFailed(false);
    setRecognition(null);
  }, [selected?.id]);
  return (
    <ScrollView contentContainerStyle={styles.scroll}>
      <Text style={styles.title}>监控与通话</Text>
      <Text style={styles.subtitle}>
        识别预览每 3 秒刷新，实时视频使用 WebRTC。
      </Text>
      {!devices.length ? (
        <Text style={styles.text}>请先创建设备并启动机器人代理。</Text>
      ) : (
        <>
          {!video && (
            <Chips
              items={devices.map(d => ({label: d.name, value: d.id}))}
              value={selected.id}
              onChange={setId}
            />
          )}
          {video ? (
            <Video
              key={selected.id}
              device={selected}
              onClose={() => setVideo(false)}
            />
          ) : (
            <View style={styles.card}>
              <Text style={styles.heading}>{selected.name} · 识别预览</Text>
              <Text style={styles.muted}>
                {selected.online ? '在线' : '离线'} ·{' '}
                {selected.status.mode === 'mock'
                  ? '模拟画面，无真实猫身份验证'
                  : '确认编号显示在画面识别框中'}
              </Text>
              <View
                style={{
                  height: 230,
                  backgroundColor: '#e4eae5',
                  marginVertical: 12,
                  borderRadius: 8,
                  overflow: 'hidden',
                }}>
                <Image
                  source={{
                    uri: `${server}/api/devices/${selected.id}/snapshot?t=${tick}`,
                    headers: {Authorization: `Bearer ${token}`},
                  }}
                  style={{width: '100%', height: '100%'}}
                  resizeMode="contain"
                  onError={() => setFailed(true)}
                  onLoad={() => setFailed(false)}
                />
                {failed && (
                  <View
                    style={{
                      position: 'absolute',
                      top: 0,
                      bottom: 0,
                      left: 0,
                      right: 0,
                      justifyContent: 'center',
                      alignItems: 'center',
                      backgroundColor: '#e4eae5',
                    }}>
                    <Text style={styles.muted}>暂无画面，请检查机器人代理</Text>
                  </View>
                )}
              </View>
              <Text style={styles.text}>
                {recognition?.stale
                  ? '识别结果已过期，等待新画面'
                  : recognition?.faces?.length
                  ? recognition.faces
                      .map((f: any) =>
                        f.number ? `猫 #${f.number}` : '未知猫',
                      )
                      .join(' · ')
                  : '当前未检测到猫'}
              </Text>
              <Text style={styles.muted}>
                连续多帧一致且达到阈值才确认编号。未知访问不参与个体基线。
              </Text>
              <Button
                title="打开实时监控 / 双向通话"
                disabled={!selected.rtc_online}
                onPress={() => setVideo(true)}
              />
              {!selected.rtc_online && (
                <Text style={styles.muted}>
                  通话端未连接，请启动 robot-mock/robot.py。
                </Text>
              )}
            </View>
          )}
        </>
      )}
    </ScrollView>
  );
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [tab, setTab] = useState('home');
  const [cats, setCats] = useState<Cat[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [reports, setReports] = useState<Record<number, HealthReport>>({});
  const [source, setSource] = useState<Source>('real');
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [form, setForm] = useState<{cat: Cat | null} | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [username, setUsername] = useState('');
  const [visionStatus, setVisionStatus] = useState<any>(null);
  const loading = useRef(false);
  const loadLatest = useRef<() => Promise<void>>(async () => {});
  const generation = useRef(0);
  const selected = cats.find(c => c.id === selectedId);
  useEffect(() => {
    setExpiredHandler(() => {
      generation.current++;
      logout();
      setAuthenticated(false);
      setCats([]);
      setDevices([]);
    });
    restoreSession()
      .then(v => setAuthenticated(v))
      .catch(() => {})
      .finally(() => setReady(true));
  }, []);
  const load = useCallback(async () => {
    if (!authenticated || loading.current) {
      return;
    }
    loading.current = true;
    setBusy(true);
    const gen = generation.current;
    try {
      const [cs, ds, me, vs] = await Promise.all([
        api<Cat[]>('/api/cats'),
        api<Device[]>('/api/devices'),
        api('/api/me'),
        api('/api/vision/status'),
      ]);
      if (gen !== generation.current) {
        return;
      }
      setCats(cs);
      setDevices(ds);
      setUsername(me.username);
      setVisionStatus(vs);
      setError('');
      const summary: Record<number, HealthReport> = {};
      for (let i = 0; i < cs.length; i += 2) {
        await Promise.all(
          cs.slice(i, i + 2).map(async c => {
            summary[c.id] = await api(
              `/api/cats/${c.id}/health?source=${source}&days=30`,
            );
          }),
        );
      }
      if (gen === generation.current) {
        setReports(summary);
      }
    } catch (e: any) {
      if (gen === generation.current) {
        setError(e.message);
      }
    } finally {
      loading.current = false;
      setBusy(false);
      if (gen !== generation.current) {
        loadLatest.current();
      }
    }
  }, [authenticated, source]);
  loadLatest.current = load;
  const refresh = () => {
    generation.current++;
    loadLatest.current();
  };
  useEffect(() => {
    generation.current++;
    setReports({});
    load();
    const timer = setInterval(() => {
      if (AppState.currentState === 'active') {
        load();
      }
    }, 20000);
    return () => clearInterval(timer);
  }, [load]);
  useEffect(() => {
    const sub = BackHandler.addEventListener('hardwareBackPress', () => {
      if (selectedId !== null) {
        setSelectedId(null);
        return true;
      }
      if (tab !== 'home') {
        setTab('home');
        return true;
      }
      return false;
    });
    return () => sub.remove();
  }, [selectedId, tab]);
  const dids = devices.map(d => d.id).join(',');
  useEffect(() => {
    if (!authenticated) {
      return;
    }
    let alive = true;
    const connections: {
      ws?: WebSocket;
      retry?: ReturnType<typeof setTimeout>;
      ping?: ReturnType<typeof setInterval>;
    }[] = [];
    dids
      .split(',')
      .filter(Boolean)
      .forEach(id => {
        const c: (typeof connections)[number] = {};
        connections.push(c);
        const connect = () => {
          if (!alive) {
            return;
          }
          const ws = new WebSocket(
            server.replace(/^http/, 'ws') + `/api/ws/device/${id}`,
          );
          c.ws = ws;
          ws.onopen = () => {
            ws.send(JSON.stringify({token}));
            c.ping = setInterval(() => {
              if (ws.readyState === 1) {
                ws.send(JSON.stringify({type: 'ping'}));
              }
            }, 20000);
          };
          ws.onmessage = e => {
            try {
              const msg = JSON.parse(e.data);
              if (msg.type === 'telemetry' || msg.type === 'command') {
                load();
              }
            } catch {}
          };
          ws.onclose = () => {
            if (c.ping) {
              clearInterval(c.ping);
            }
            if (alive) {
              c.retry = setTimeout(connect, 5000);
            }
          };
          ws.onerror = () => ws.close();
        };
        connect();
      });
    return () => {
      alive = false;
      connections.forEach(c => {
        if (c.retry) {
          clearTimeout(c.retry);
        }
        if (c.ping) {
          clearInterval(c.ping);
        }
        c.ws?.close();
      });
    };
  }, [authenticated, dids, load]);
  if (!ready) {
    return (
      <SafeAreaView style={[styles.page, {justifyContent: 'center'}]}>
        <ActivityIndicator color={colors.green} />
      </SafeAreaView>
    );
  }
  if (!authenticated) {
    return (
      <SafeAreaView style={styles.page}>
        <StatusBar barStyle="dark-content" backgroundColor={colors.bg} />
        <Login
          onLogin={() => {
            generation.current++;
            setAuthenticated(true);
          }}
        />
      </SafeAreaView>
    );
  }
  const reminders = cats
    .flatMap(c =>
      (reports[c.id]?.alerts || [])
        .filter(a => !a.acknowledged)
        .map(a => ({...a, cat: c})),
    )
    .sort((a, b) => b.day.localeCompare(a.day));
  const catCard = (c: Cat) => {
    const r = reports[c.id],
      last = r?.days[r.days.length - 1];
    return (
      <Pressable
        key={c.id}
        style={styles.card}
        onPress={() => {
          setSelectedId(c.id);
          setTab('cats');
        }}
        accessibilityRole="button"
        accessibilityLabel={`查看猫 ${c.number} ${c.name}`}>
        <View style={[styles.row, {flexWrap: 'nowrap'}]}>
          {c.photos[0] ? (
            <Image
              source={photoSource(c.photos[0])}
              style={{width: 58, height: 58, borderRadius: 8}}
            />
          ) : (
            <View
              style={{
                width: 58,
                height: 58,
                borderRadius: 8,
                backgroundColor: '#e5eee7',
                alignItems: 'center',
                justifyContent: 'center',
              }}>
              <Text style={{fontSize: 23, color: colors.green}}>
                #{c.number}
              </Text>
            </View>
          )}
          <View style={{flex: 1}}>
            <Text style={styles.heading}>
              {c.name}
              {c.demo ? ' · 演示' : ''}
            </Text>
            <Text style={styles.muted}>
              {c.photo_count} 张照片 ·{' '}
              {last ? `今日 ${last.visits} 次如厕` : '暂无统计'}
            </Text>
          </View>
          <Text style={{fontSize: 24, color: colors.muted}}>›</Text>
        </View>
      </Pressable>
    );
  };
  return (
    <SafeAreaView style={styles.page}>
      <StatusBar barStyle="dark-content" backgroundColor={colors.bg} />
      <View
        style={{
          paddingHorizontal: 18,
          paddingVertical: 12,
          borderBottomWidth: 1,
          borderColor: colors.line,
          flexDirection: 'row',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
        <Text style={{fontWeight: '700', fontSize: 18, color: colors.ink}}>
          猫咪管家
        </Text>
        <Pressable
          onPress={() =>
            Alert.alert('退出登录', `当前用户：${username}`, [
              {text: '取消'},
              {
                text: '退出',
                onPress: async () => {
                  generation.current++;
                  await logout();
                  setAuthenticated(false);
                  setSelectedId(null);
                  setTab('home');
                },
              },
            ])
          }>
          <Text style={styles.muted}>{username} · 退出</Text>
        </Pressable>
      </View>
      {!!error && (
        <View style={{padding: 12, backgroundColor: '#fff0eb'}}>
          <Text style={styles.error}>{error}</Text>
          <Button title="重新连接" secondary onPress={load} />
        </View>
      )}
      <View style={{flex: 1}}>
        {tab === 'home' && (
          <ScrollView
            contentContainerStyle={styles.scroll}
            refreshControl={
              <RefreshControl refreshing={busy} onRefresh={load} />
            }>
            <Text style={styles.title}>今日概览</Text>
            <Text style={styles.subtitle}>照顾每一只猫，留意日常变化。</Text>
            <SourcePicker source={source} setSource={setSource} />
            <View style={styles.card}>
              <Text style={styles.heading}>
                {cats.length} 只猫 · {devices.filter(d => d.online).length}/
                {devices.length} 台设备在线
              </Text>
              <Text style={styles.muted}>
                {source === 'mock'
                  ? '当前为模拟数据，不能判断真实猫健康。'
                  : '真实数据不包含演示记录；健康提醒仅供观察参考。'}
              </Text>
            </View>
            {!devices.length && (
              <View style={styles.card}>
                <Text style={styles.heading}>首次使用</Text>
                <Text style={styles.text}>
                  {
                    '1. 创建设备，保存连接密钥。\n2. 新增猫档案并上传参考照片。\n3. 启动模拟端或生成演示数据。'
                  }
                </Text>
                <Button title="前往设备页" onPress={() => setTab('devices')} />
              </View>
            )}
            {visionStatus && !visionStatus.ready && (
              <View style={styles.card}>
                <Text style={[styles.text, {color: colors.amber}]}>
                  猫脸识别模型未安装
                </Text>
                <Text style={styles.muted}>
                  请按说明安装附带模型，其他功能可独立使用。
                </Text>
              </View>
            )}
            <Text style={styles.heading}>猫咪档案</Text>
            {cats.map(catCard)}
            <Button
              title="新增猫咪"
              secondary
              onPress={() => setForm({cat: null})}
            />
            <View style={styles.card}>
              <Text style={styles.heading}>
                未查看健康提醒 · {reminders.length}
              </Text>
              {reminders.length ? (
                reminders.slice(0, 6).map(a => (
                  <Pressable
                    key={a.key}
                    onPress={() => {
                      setSelectedId(a.cat.id);
                      setTab('cats');
                    }}
                    style={{
                      paddingVertical: 10,
                      borderBottomWidth: 1,
                      borderColor: colors.line,
                    }}>
                    <Text style={[styles.text, {color: colors.amber}]}>
                      #{a.cat.number} {a.cat.name} · {a.message}
                    </Text>
                    <Text style={styles.muted}>{a.day} · 点按查看详情</Text>
                  </Pressable>
                ))
              ) : (
                <Text style={styles.muted}>
                  暂无未查看提醒。数据不足时仍需继续监测。
                </Text>
              )}
            </View>
          </ScrollView>
        )}
        {tab === 'cats' &&
          (selected ? (
            <CatDetail
              key={selected.id}
              cat={selected}
              source={source}
              setSource={setSource}
              back={() => setSelectedId(null)}
              edit={() => setForm({cat: selected})}
              reload={refresh}
            />
          ) : (
            <ScrollView
              contentContainerStyle={styles.scroll}
              refreshControl={
                <RefreshControl refreshing={busy} onRefresh={load} />
              }>
              <Text style={styles.title}>多猫档案</Text>
              <Text style={styles.subtitle}>独立身份，独立健康记录。</Text>
              {cats.map(catCard)}
              <Button title="新增猫咪" onPress={() => setForm({cat: null})} />
            </ScrollView>
          ))}
        {tab === 'monitor' && <Monitor devices={devices} />}
        {tab === 'devices' && (
          <DevicePage
            devices={devices}
            source={source}
            setSource={setSource}
            refresh={refresh}
          />
        )}
      </View>
      <View
        style={{
          flexDirection: 'row',
          borderTopWidth: 1,
          borderColor: colors.line,
          backgroundColor: 'white',
        }}>
        {[
          {id: 'home', label: '概览'},
          {id: 'cats', label: '猫咪'},
          {id: 'monitor', label: '监控'},
          {id: 'devices', label: '设备'},
        ].map(t => (
          <Pressable
            key={t.id}
            accessibilityRole="tab"
            accessibilityState={{selected: tab === t.id}}
            onPress={() => {
              setTab(t.id);
              if (t.id !== 'cats') {
                setSelectedId(null);
              }
            }}
            style={{flex: 1, alignItems: 'center', paddingVertical: 17}}>
            <Text
              style={{
                fontWeight: tab === t.id ? '700' : '400',
                color: tab === t.id ? colors.green : colors.muted,
                fontSize: 15,
              }}>
              {t.label}
            </Text>
          </Pressable>
        ))}
      </View>
      {form && (
        <CatForm cat={form.cat} close={() => setForm(null)} saved={refresh} />
      )}
    </SafeAreaView>
  );
}
