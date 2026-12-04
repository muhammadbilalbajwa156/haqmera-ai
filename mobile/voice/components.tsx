import React from "react";
import { Linking, Platform, Pressable, StyleSheet, Text, View, type StyleProp, type TextStyle, type ViewStyle } from "react-native";
import type { VoiceLanguage, VoiceScript } from "../api/voice";
import { arabicFont, Icon } from "../ui";
import { localeTag } from "../locale";
import type { Line, Review } from "./assistant";
import { voiceCopy, type VoiceCopy } from "./copy";

export function VoiceLabel({ language, script, children, style, live, numeric }: {
  language: VoiceLanguage;
  children: React.ReactNode;
  script?: VoiceScript;
  style?: StyleProp<TextStyle>;
  live?: boolean;
  numeric?: boolean;
}) {
  const rtl = language !== "en" && script !== "roman" && !numeric;
  const tag = script === "roman" ? `${language}-Latn-PK` : localeTag(language);
  return (
    <Text
      accessibilityLanguage={tag}
      {...(Platform.OS === "web" ? { lang: tag } : {})}
      accessibilityLiveRegion={live ? "polite" : undefined}
      style={[{
        color: "#032d1d", fontFamily: rtl ? arabicFont() : "Inter_400Regular",
        writingDirection: rtl ? "rtl" : "ltr", textAlign: rtl ? "right" : undefined,
      }, style, rtl && { fontFamily: arabicFont(), letterSpacing: 0 }]}
    >
      {children}
    </Text>
  );
}

export function VoiceButton({ label, onPress, children, style, disabled = false, selected, hitSlop }: {
  hitSlop?: number;
  label: string;
  onPress: () => void;
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
  disabled?: boolean;
  selected?: boolean;
}) {
  return (
    <Pressable
      accessibilityLabel={label}
      accessibilityRole="button"
      accessibilityState={{ disabled, selected }}
      aria-pressed={selected}
      disabled={disabled}
      hitSlop={hitSlop}
      onPress={onPress}
      style={({ pressed }) => [style, disabled && styles.disabled, pressed && styles.pressed]}
    >
      {children}
    </Pressable>
  );
}

export function SmallVoiceButton({ label, language, onPress, primary, selected, disabled }: {
  label: VoiceCopy; language: VoiceLanguage; onPress: () => void;
  primary?: boolean; disabled?: boolean; selected?: boolean;
}) {
  const localized = voiceCopy(language, label);
  return (
    <VoiceButton label={localized} onPress={onPress} disabled={disabled} selected={selected}
      style={[styles.button, (primary || selected) && styles.primary]}>
      <VoiceLabel language={language} style={[styles.buttonLabel, (primary || selected) && styles.light]}>
        {localized}
      </VoiceLabel>
    </VoiceButton>
  );
}

export function TranscriptText({ line, language }: { line: Line; language: VoiceLanguage }) {
  return (
    <>
      <VoiceLabel language={line.language ?? language} script={line.script}
        style={[styles.message, (line.language ?? language) !== "en" && line.script !== "roman" && styles.messageRtl]}>{line.text}</VoiceLabel>
      {line.links?.map(({ url, title, section }, index) => {
        let link: URL;
        try { link = new URL(url); } catch { return null; }
        if (link.protocol !== "https:" && link.protocol !== "http:") return null;
        const name = [title ?? link.hostname, section].filter(Boolean).join(" · ");
        return (
          <Text key={index} accessibilityRole="link" style={styles.link}
            onPress={() => {
              if (Platform.OS === "web") window.open(link.href, "_blank", "noopener,noreferrer");
              else void Linking.openURL(link.href).catch(() => undefined);
            }}>
            {name}
          </Text>
        );
      })}
    </>
  );
}

export function Proposal({ review, language, onDecision }: {
  review: Review; language: VoiceLanguage; onDecision: (approved: boolean) => void;
}) {
  const t = (key: VoiceCopy) => voiceCopy(language, key);
  const rtl = language !== "en";
  const fields = [["amount_pkr", "amount"], ["work_date", "workDate"], ["payment_date", "paymentDate"]] as const;
  return (
    <View accessibilityLabel={t("review")} style={styles.proposal}>
      <View style={styles.proposalHead}>
        <View style={styles.proposalIcon}><Icon name="file-document-outline" size={25} /></View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <VoiceLabel language={review.language ?? language} script={review.script} style={styles.proposalTitle}>{review.summary}</VoiceLabel>
          <VoiceLabel language={language} style={styles.proposalSubtitle}>{t("reviewBefore")}</VoiceLabel>
        </View>
      </View>
      {review.amounts.map((row, index) => (
        <View key={index} style={[styles.readbackRow, { direction: rtl ? "rtl" : "ltr" }]}>
          {fields.map(([key, label]) => row[key] != null && (
            <View key={key} style={styles.readback}>
              <VoiceLabel language={language} style={styles.proposalSubtitle}>{t(label)}</VoiceLabel>
              <VoiceLabel language={language} numeric style={styles.numeric}>{row[key]}</VoiceLabel>
            </View>
          ))}
        </View>
      ))}
      {review.needsEmployer && <VoiceLabel language={language} style={styles.proposalSubtitle}>{t("reviewEmployer")}</VoiceLabel>}
      {review.busy && <VoiceLabel language={language} live style={styles.proposalSubtitle}>{t("reviewing")}</VoiceLabel>}
      <View style={[styles.row, { justifyContent: "flex-end" }]}>
        <SmallVoiceButton label="decline" language={language} onPress={() => onDecision(false)}
          disabled={review.busy || review.decision?.approved === true} />
        <SmallVoiceButton label="approve" language={language} onPress={() => onDecision(true)} primary
          disabled={review.busy || review.needsEmployer || review.decision?.approved === false} />
      </View>
    </View>
  );
}

export const voiceStyles = StyleSheet.create({
  card: { padding: 10, borderRadius: 16, borderWidth: 1, borderColor: "#e5ecd9",
    backgroundColor: "#fffdf7", gap: 6 },
  heading: { fontSize: 14, fontFamily: "Inter_700Bold" },
  body: { fontSize: 12, lineHeight: 18 },
  message: { fontSize: 10.7, lineHeight: 14, color: "#090d09", letterSpacing: -0.2 },
  messageRtl: { fontSize: 12, lineHeight: 20 },
  proposal: { borderRadius: 16, borderWidth: 0.7, borderColor: "white", backgroundColor: "#fffdf7e6", paddingHorizontal: 14,
    paddingVertical: 10, gap: 7, boxShadow: "0px 3px 5px #55452d20" },
  proposalHead: { flexDirection: "row", alignItems: "center", gap: 9 },
  proposalIcon: { width: 33, height: 33, borderRadius: 18, backgroundColor: "#edf4df", alignItems: "center", justifyContent: "center" },
  proposalTitle: { fontFamily: "Inter_700Bold", fontSize: 11.5, letterSpacing: -0.3 },
  proposalSubtitle: { fontSize: 9.5, color: "#5f6a5f", marginTop: 2 },
  readbackRow: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  link: { minHeight: 36, paddingVertical: 8, color: "#00622d", textDecorationLine: "underline" },
  readback: { flexGrow: 1, borderRadius: 10, backgroundColor: "#f1f7e8", paddingHorizontal: 8, paddingVertical: 4 },
  numeric: { fontSize: 12, fontFamily: "Inter_700Bold", fontVariant: ["tabular-nums"] },
  button: { minWidth: 48, minHeight: 48, paddingHorizontal: 12, justifyContent: "center", borderRadius: 18,
    backgroundColor: "#f1f6e8", borderWidth: 1, borderColor: "#dae7ca" },
  buttonLabel: { fontSize: 12, textAlign: "center" },
  primary: { backgroundColor: "#00622d", borderColor: "#00622d" },
  light: { color: "white" },
  disabled: { opacity: 0.45 },
  pressed: { opacity: 0.76 },
});
const styles = voiceStyles;
