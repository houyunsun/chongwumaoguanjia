import React, {useState} from 'react';
import {ScrollView, Text, useWindowDimensions, View} from 'react-native';
import Svg, {Line, Rect, Text as SvgText} from 'react-native-svg';
import {Day} from './api';
import {Chips, colors, styles} from './ui';

const metrics = [
  {value: 'visits', label: '次数', unit: '次', range: [1, 7]},
  {value: 'average_s', label: '平均时长', unit: '秒', range: [4.67, 132]},
  {value: 'clump_g', label: '结团重量', unit: '克', range: null},
];
export default function Chart({days}: {days: Day[]}) {
  const [metric, setMetric] = useState('visits');
  const {width: screen} = useWindowDimensions();
  const info = metrics.find(x => x.value === metric)!;
  const vals = days.map(d => (d as any)[metric] as number | null);
  const max = Math.max(...vals.map(v => v || 0), info.range?.[1] || 1) * 1.15;
  const width = Math.max(screen - 70, days.length * 24 + 56);
  const h = 185,
    bottom = 148,
    plot = 115;
  const x = (i: number) => 42 + (i * (width - 55)) / Math.max(days.length, 1);
  const y = (v: number) => bottom - (v / max) * plot;
  return (
    <View style={styles.card}>
      <Text style={styles.heading}>健康趋势</Text>
      <Chips items={metrics} value={metric} onChange={setMetric} />
      <Text style={styles.muted}>
        单位：{info.unit} · 浅色为监测不完整 · 空白为缺失数据
      </Text>
      <ScrollView horizontal showsHorizontalScrollIndicator>
        <Svg
          width={width}
          height={h}
          accessibilityLabel={`${info.label}趋势图`}>
          {[0, 0.5, 1].map(f => (
            <React.Fragment key={f}>
              <Line
                x1={36}
                x2={width - 8}
                y1={y(max * f)}
                y2={y(max * f)}
                stroke={colors.line}
              />
              <SvgText
                x={31}
                y={y(max * f) + 4}
                textAnchor="end"
                fontSize={10}
                fill={colors.muted}>
                {Math.round(max * f)}
              </SvgText>
            </React.Fragment>
          ))}
          {info.range?.map(v => (
            <Line
              key={v}
              x1={36}
              x2={width - 8}
              y1={y(v)}
              y2={y(v)}
              stroke="#b9873f"
              strokeDasharray="4,4"
            />
          ))}
          {vals.map((v, i) => (
            <React.Fragment key={days[i].day}>
              {v !== null && (
                <Rect
                  x={x(i)}
                  y={y(v)}
                  width={Math.max(6, (width - 55) / days.length - 6)}
                  height={Math.max(1, bottom - y(v))}
                  rx={2}
                  fill={
                    days[i].alerts.some(a => a.metric === metric)
                      ? '#b9873f'
                      : days[i].complete
                      ? colors.green
                      : '#a8bdb0'
                  }
                />
              )}
              {(i % Math.max(1, Math.round(days.length / 6)) === 0 ||
                i === days.length - 1) && (
                <SvgText
                  x={x(i) + 4}
                  y={169}
                  textAnchor="middle"
                  fontSize={10}
                  fill={colors.muted}>
                  {days[i].day.slice(5)}
                </SvgText>
              )}
            </React.Fragment>
          ))}
        </Svg>
      </ScrollView>
      <Text style={styles.muted}>
        {info.range
          ? '虚线：论文参考区间；平均时长按每日平均值统计。'
          : '含猫砂结团总重量；无论文正常阈值，按个体基线观察。'}
      </Text>
    </View>
  );
}
