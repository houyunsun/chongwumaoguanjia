import React from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';

export const colors = {
  bg: '#f3f6f4',
  card: '#ffffff',
  ink: '#1e3028',
  muted: '#596b62',
  green: '#246b4a',
  line: '#d5dfd8',
  amber: '#995b13',
  red: '#b73535',
};
export const styles = StyleSheet.create({
  page: {flex: 1, backgroundColor: colors.bg},
  scroll: {padding: 18, paddingBottom: 30},
  title: {fontSize: 25, fontWeight: '700', color: colors.ink, marginBottom: 6},
  subtitle: {
    color: colors.muted,
    fontSize: 14,
    lineHeight: 22,
    marginBottom: 15,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 16,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: colors.line,
  },
  heading: {
    fontSize: 18,
    fontWeight: '600',
    color: colors.ink,
    marginBottom: 10,
  },
  text: {fontSize: 15, color: colors.ink, lineHeight: 23},
  muted: {fontSize: 13, color: colors.muted, lineHeight: 20},
  row: {flexDirection: 'row', alignItems: 'center', gap: 10, flexWrap: 'wrap'},
  input: {
    borderWidth: 1,
    borderColor: colors.line,
    color: colors.ink,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 12,
    fontSize: 16,
    backgroundColor: 'white',
    marginBottom: 13,
  },
  label: {fontSize: 14, fontWeight: '500', color: colors.ink, marginBottom: 7},
  error: {color: colors.red, fontSize: 14, lineHeight: 21, marginBottom: 12},
  spacer: {height: 12},
});
export function Button({
  title,
  onPress,
  busy = false,
  secondary = false,
  danger = false,
  disabled = false,
}: {
  title: string;
  onPress: () => void;
  busy?: boolean;
  secondary?: boolean;
  danger?: boolean;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={title}
      disabled={disabled || busy}
      onPress={onPress}
      style={({pressed}) => ({
        backgroundColor: secondary
          ? '#e8efe9'
          : danger
          ? colors.red
          : colors.green,
        minHeight: 46,
        borderRadius: 8,
        paddingHorizontal: 16,
        paddingVertical: 12,
        alignItems: 'center',
        justifyContent: 'center',
        opacity: disabled || busy ? 0.55 : pressed ? 0.75 : 1,
        marginVertical: 4,
      })}>
      {busy ? (
        <ActivityIndicator color={secondary ? colors.green : 'white'} />
      ) : (
        <Text
          style={{
            color: secondary ? colors.green : 'white',
            fontWeight: '600',
            fontSize: 15,
          }}>
          {title}
        </Text>
      )}
    </Pressable>
  );
}
export function Field({
  label,
  value,
  onChange,
  placeholder,
  secure = false,
  numeric = false,
  multiline = false,
}: {
  label: string;
  value: string;
  onChange: (s: string) => void;
  placeholder?: string;
  secure?: boolean;
  numeric?: boolean;
  multiline?: boolean;
}) {
  return (
    <View>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        value={value}
        onChangeText={onChange}
        placeholder={placeholder}
        placeholderTextColor="#829087"
        autoCapitalize="none"
        autoCorrect={false}
        secureTextEntry={secure}
        keyboardType={numeric ? 'decimal-pad' : 'default'}
        multiline={multiline}
        style={[
          styles.input,
          multiline && {minHeight: 90, textAlignVertical: 'top'},
        ]}
      />
    </View>
  );
}
export function Chips({
  items,
  value,
  onChange,
}: {
  items: {label: string; value: string}[];
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <View style={[styles.row, {marginBottom: 12}]}>
      {items.map(i => (
        <Pressable
          key={i.value}
          accessibilityRole="button"
          accessibilityState={{selected: i.value === value}}
          onPress={() => onChange(i.value)}
          style={{
            paddingHorizontal: 14,
            paddingVertical: 10,
            borderRadius: 7,
            backgroundColor: value === i.value ? colors.green : '#e6ede7',
          }}>
          <Text
            style={{
              fontSize: 14,
              color: value === i.value ? 'white' : colors.ink,
            }}>
            {i.label}
          </Text>
        </Pressable>
      ))}
    </View>
  );
}
export function SourcePicker({
  source,
  setSource,
}: {
  source: string;
  setSource: (s: any) => void;
}) {
  return (
    <Chips
      items={[
        {label: '真实数据', value: 'real'},
        {label: '模拟数据', value: 'mock'},
      ]}
      value={source}
      onChange={setSource}
    />
  );
}
