import React, { useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import {
  AppState,
  Image,
  Pressable,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  useWindowDimensions,
  View,
} from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import Svg, { Circle, Path } from "react-native-svg";
import { arabicFont, Icon, Label, Tap, type IconName } from "./ui";
import { translate, useLocale } from "./locale";
import { amount, normalizeDigits } from "./model";
import { useRemote, useWorkspace } from "./workspace";
import { playReply } from "./onboardingVoice";
import { AuthError, authErrorKey } from "./api/auth";
import { LOCAL_DEV_LOGIN } from "./api/config";
import { useAuth } from "./api/session";
import { getSpeech, type SpeechSource } from "./api/shell";
import { bankClip, bankSentences } from "./voice/bank";
import { getVoicePreferences } from "./api/voice";
import { sharedAudio } from "./voice/audio";
import * as DocumentPicker from "expo-document-picker";
import { evidenceTypes, initialVoiceState, VoiceAssistant } from "./voice/assistant";
import { Proposal, SmallVoiceButton, TranscriptText, VoiceButton, VoiceLabel, voiceStyles } from "./voice/components";
import { voiceCopy, type VoiceCopy } from "./voice/copy";

const ink = "#032d1d";
const bold = "Inter_700Bold";
const avatar = require("./assets/avatar.png");
const welcomeWorkers = require("./assets/welcome-workers.png");
const woman = require("./assets/assistant-woman.png");

export function Brand({
  stacked = false,
  small = false,
}: {
  stacked?: boolean;
  small?: boolean;
}) {
  const { locale } = useLocale();
  return (
    <View
      style={{
        alignItems: "center",
        flexDirection: stacked ? "column" : "row",
        gap: stacked ? 0 : 5,
      }}
    >
      <Svg
        width={small ? 25 : stacked ? 49 : 39}
        height={small ? 25 : stacked ? 42 : 36}
        viewBox="0 0 100 86"
        accessibilityLabel={translate("HaqMera logo", locale)}
      >
        <Circle cx="50" cy="9" r="7" fill={ink} />
        <Path
          d="M47 20 Q50 16 53 20 L57 31 Q60 42 54 59 L54 68 Q55 74 71 77 L71 82 H29 V77 Q45 74 46 68 V59 Q40 43 43 31 Z"
          fill="#087329"
        />
        <Path
          d="M48 26 Q35 16 18 27 M52 26 Q65 16 82 27"
          stroke="#087329"
          strokeWidth="6"
          fill="none"
          strokeLinecap="round"
        />
        <Path
          d="M18 27 L3 61 M18 27 L33 61 M82 27 L67 61 M82 27 L97 61"
          stroke="#ff7b19"
          strokeWidth="2.8"
          fill="none"
        />
        <Path d="M1 61 Q18 83 35 61 Z M65 61 Q82 83 99 61 Z" fill="#05852c" />
        <Circle cx="18" cy="27" r="3" fill="#ff7b19" />
        <Circle cx="82" cy="27" r="3" fill="#ff7b19" />
      </Svg>
      {!small && (
        <View>
          <Label
            style={{
              fontFamily: bold,
              fontSize: stacked ? 23 : 24,
              letterSpacing: -1.2,
            }}
          >
            {locale === "en" ? "HaqMera" : "حق میرا"}
          </Label>
          <View style={{ flexDirection: "row", gap: 2, marginTop: -1 }}>
            <View
              style={{
                height: 2,
                width: "47%",
                backgroundColor: "#07943b",
                borderTopLeftRadius: 30,
              }}
            />
            <View
              style={{
                height: 2,
                width: "52%",
                backgroundColor: "#ff7b19",
                borderTopRightRadius: 30,
              }}
            />
          </View>
        </View>
      )}
    </View>
  );
}

function Waveform({ size = 1 }: { size?: number }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4 * size }}>
      {[5, 13, 22, 14, 6].map((h, i) => (
        <View
          key={i}
          style={{
            height: h * size,
            width: 3 * size,
            borderRadius: 4,
            backgroundColor: "#99df54",
          }}
        />
      ))}
    </View>
  );
}
function NewBackground({
  height,
  skyline = false,
}: {
  height: number;
  skyline?: boolean;
}) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <LinearGradient
        colors={["#fff4ed", "#faf5f1", "#fff7f2"]}
        style={StyleSheet.absoluteFill}
      />
      <LinearGradient
        colors={["#b6ddff", "#e5f2f800"]}
        start={{ x: 1, y: 0 }}
        end={{ x: 0, y: 1 }}
        style={{
          position: "absolute",
          top: 0,
          right: 0,
          width: 310,
          height: 220,
        }}
      />
      {skyline && (
        <Svg
          width={390}
          height={65}
          viewBox="0 0 390 80"
          style={{ position: "absolute", bottom: height * 0.025 }}
        >
          <Path
            d="M105 70 V49 H113 V42 H117 V49 H125 V65 H138 V49 Q136 37 148 32 Q160 37 158 49 V65 H169 V39 Q165 21 191 11 Q216 21 212 39 V65 H224 V49 Q222 37 234 32 Q246 37 244 49 V65 H258 V49 H264 V40 H268 V49 H275 V70Z M123 67 V20 H127 V67 M253 67 V20 H257 V67 M147 41 V24 H150 V41 M232 41 V24 H235 V41 M190 15 V2 H192 V15"
            fill="#badba9"
            opacity=".7"
          />
        </Svg>
      )}
      <Svg
        width={390}
        height={height * 0.13}
        viewBox="0 0 390 90"
        preserveAspectRatio="none"
        style={{ position: "absolute", bottom: 0 }}
      >
        <Path
          d="M0 18 C90 4 135 114 248 61 C302 37 344 13 390 25 L390 90 H0Z"
          fill="#ffe0bd"
        />
        <Path
          d="M0 31 C102 31 129 100 238 81 C320 62 345 41 390 48 V90 H0Z"
          fill="#ff9738"
        />
        <Path
          d="M0 90 C104 98 162 61 220 65 C301 69 300 4 390 7 V90Z"
          fill="#a9d19b"
        />
        <Path d="M80 90 C210 94 262 51 390 32 V90Z" fill="#008638" />
      </Svg>
    </View>
  );
}

export function Welcome({
  height,
  onContinue,
  onVoice,
  onRegister,
}: {
  height: number;
  onContinue: () => void;
  onVoice: () => void;
  onRegister: () => void;
}) {
  const { locale, setLocale } = useLocale();
  return (
    <>
      <NewBackground height={height} skyline />
      <Image
        source={welcomeWorkers}
        style={{
          position: "absolute",
          right: -8,
          top: height * 0.045,
          width: 295,
          height: height * 0.30,
        }}
        resizeMode="contain"
      />
      <Svg
        pointerEvents="none"
        width={390}
        height={height * 0.1}
        viewBox="0 0 390 80"
        preserveAspectRatio="none"
        style={{ position: "absolute", top: height * 0.251 }}
      >
        <Path
          d="M0 70 C90 95 180 80 270 29 C330 0 355 0 390 8 L390 80 H0Z"
          fill="#b5d69a"
        />
        <Path d="M150 80 C235 73 298 -7 390 11 V80Z" fill="#07933c" />
        <Path
          d="M258 80 C320 44 338 18 390 23 V80Z"
          fill="#ff9827"
          stroke="#fff9ef"
          strokeWidth="3"
        />
      </Svg>
      <View style={{ position: "absolute", left: 30, top: height * 0.035 }}>
        <Brand stacked />
      </View>
      <View
        style={{
          position: "absolute",
          left: 23,
          top: height * 0.174,
          width: 145,
        }}
      >
        <Label style={[n.welcomeTitle, locale !== "en" && { fontSize: 26 }]}>
          Welcome to
        </Label>
        {locale === "en" ? (
          <Label
            style={{ fontFamily: bold, fontSize: 30, letterSpacing: -1.4 }}
          >
            Haq
            <Label style={{ color: "#087d2d", fontFamily: bold }}>Mera</Label>
          </Label>
        ) : (
          <Label style={{ fontFamily: bold, fontSize: 27 }}>HaqMera</Label>
        )}
        <View style={n.orangeUnderline} />
      </View>
      <Tap
        label="Speak or Select Language"
        onPress={onVoice}
        style={[
          n.welcomeAssistant,
          { top: height * 0.35, height: height * 0.153 },
        ]}
      >
        <Image source={woman} style={n.womanPortrait} />
        <View
          style={{
            position: "absolute",
            left: 112,
            top: height * 0.028,
            right: 10,
          }}
        >
          <View style={n.assistantBadge}>
            <View style={n.presenceHalo}>
              <View style={n.presenceDot} />
            </View>
            <Label style={n.assistantName}>HaqMera Assistant</Label>
          </View>
          <Label
            style={[n.selectTitle, locale !== "en" && { fontSize: 18 }]}
            numberOfLines={2}
          >
            Speak or Select Language
          </Label>
        </View>
        <View style={{ position: "absolute", right: 15, top: 15 }}>
          <Waveform size={1.1} />
        </View>
      </Tap>
      <View
        style={[n.languageRow, { top: height * 0.535, height: height * 0.13 }]}
      >
        {(
          [
            { value: "ur", label: "Urdu", glyph: "☾" },
            { value: "en", label: "English", glyph: "A" },
            { value: "pa", label: "Punjabi", glyph: "پ" },
          ] as const
        ).map((item) => {
          const selected = locale === item.value;
          return (
            <Tap
              key={item.value}
              label={item.label}
              selected={selected}
              onPress={() => setLocale(item.value)}
              style={[n.languageOption, selected && n.selectedLanguage]}
            >
              {selected && (
                <LinearGradient
                  colors={["#0b912e", "#005f26", "#003e22"]}
                  style={[StyleSheet.absoluteFill, { borderRadius: 19 }]}
                />
              )}
              {item.value === "ur" ? (
                <View style={{ height: 38, justifyContent: "center" }}>
                  <Svg width={34} height={30} viewBox="0 0 38 34">
                    <Path
                      d="M25 2 C17 4 13 9 13 17 C13 25 17 30 25 32 C12 35 3 27 3 17 C3 7 12 -1 25 2Z"
                      fill={selected ? "white" : ink}
                    />
                    <Path
                      d="M28 6 L30 11 L35 11 L31 14 L33 19 L28 16 L24 19 L25 14 L21 11 L26 11Z"
                      fill={selected ? "white" : ink}
                    />
                  </Svg>
                </View>
              ) : (
                <Label
                  style={[
                    n.languageGlyph,
                    { color: selected ? "white" : ink },
                    item.value === "pa" && { fontFamily: "Inter_700Bold" },
                  ]}
                >
                  {item.glyph}
                </Label>
              )}
              <Label
                style={[n.languageLabel, { color: selected ? "white" : ink }]}
              >
                {item.label}
              </Label>
              {selected && (
                <View style={n.selectedTick}>
                  <Icon name="check" size={17} color="white" />
                </View>
              )}
            </Tap>
          );
        })}
      </View>
      <Tap
        label="Login / Register"
        onPress={onContinue}
        style={[n.login, { top: height * 0.719, height: height * 0.082 }]}
      >
        <LinearGradient
          colors={["#098731", "#006025", "#003d20"]}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={StyleSheet.absoluteFill}
        />
        <Icon name="account-plus" size={25} color="white" />
        <Label style={n.loginLabel}>Login / Register</Label>
      </Tap>
      <Tap label="Create account" onPress={onRegister} style={[n.skip, { top: height * 0.028 }]}>
        <Icon name="account-plus" size={14} />
        <Label style={n.skipLabel}>Create account</Label>
      </Tap>
    </>
  );
}

const heroArt = {
  worker: require("./assets/worker-hero.png"),
  welcome: require("./assets/welcome-workers.png"),
};
/** The approved inner-page header (brand, round back button, hero art, icon title and green wave) in a scrolling layout. */
export function HeroFrame({
  title,
  subtitle,
  icon,
  art = "worker",
  minHeight = 732,
  compact = false,
  onBack,
  children,
}: {
  title: string;
  subtitle?: string;
  icon: IconName;
  art?: keyof typeof heroArt;
  minHeight?: number;
  compact?: boolean;
  onBack: () => void;
  children: React.ReactNode;
}) {
  const { locale } = useLocale();
  const rtl = locale !== "en";
  return (
    <View style={{ minHeight, paddingBottom: compact ? 24 : 86 }}>
      <NewBackground height={minHeight} />
      <View style={[hero.header, compact && hero.compactHeader]}>
        <View style={hero.brand}>
          <Brand />
        </View>
        <Tap label="Go back" onPress={onBack} style={hero.back}>
          <Icon name={rtl ? "arrow-right" : "arrow-left"} size={23} />
        </Tap>
        <View pointerEvents="none" style={[hero.artClip, art === "welcome" && { width: 190 }, compact && hero.compactArtClip]}>
          <Image
            source={heroArt[art]}
            resizeMode="contain"
            style={[art === "welcome" ? hero.welcomeArt : hero.workerArt, compact && hero.compactArt]}
          />
        </View>
        <View style={[hero.copy, compact && hero.compactCopy]}>
          <View style={[hero.titleRow, rtl && { flexDirection: "row-reverse" }]}>
            <Icon name={icon} size={28} />
            <Label accessibilityRole="header" style={[hero.title, (compact || title.length > 18) && { fontSize: 19 }]}>
              {title}
            </Label>
          </View>
          {!!subtitle && <Label style={hero.subtitle}>{subtitle}</Label>}
        </View>
        <Svg
          pointerEvents="none"
          width={390}
          height={31}
          viewBox="0 0 390 50"
          preserveAspectRatio="none"
          style={{ position: "absolute", top: compact ? 119 : 160 }}
        >
          <Path d="M0 4 Q97 67 221 25 Q324 -8 390 19 V50 H0Z" fill="#dcebc7" />
          <Path d="M25 24 Q106 64 229 22 Q326 -5 390 18" fill="none" stroke="#02853e" strokeWidth="5" />
          <Path d="M178 50 Q298 13 390 29 V50Z" fill="#ffb152" />
        </Svg>
      </View>
      <View style={[hero.content, compact && hero.compactContent]}>{children}</View>
    </View>
  );
}
/** Segmented pill tabs in the approved style. */
export function ShellTabs<T extends string>({
  tabs,
  value,
  onChange,
  disabled,
}: {
  tabs: { value: T; label: string; icon?: IconName }[];
  value: T;
  onChange: (value: T) => void;
  disabled?: boolean;
}) {
  const { locale } = useLocale();
  return (
    <View style={[hero.tabs, locale !== "en" && { flexDirection: "row-reverse" }]}>
      {tabs.map((tab) => {
        const selected = tab.value === value;
        return (
          <Pressable
            key={tab.value}
            accessibilityRole="button"
            accessibilityLabel={translate(tab.label, locale)}
            accessibilityState={{ selected, disabled }}
            aria-pressed={selected}
            disabled={disabled}
            onPress={() => onChange(tab.value)}
            style={[hero.tab, selected && hero.tabSelected]}
          >
            {selected && (
              <LinearGradient
                  colors={["#087b31", "#005c2a"]}
                start={{ x: 0, y: 0 }}
                end={{ x: 1, y: 1 }}
                style={[StyleSheet.absoluteFill, { borderRadius: 15 }]}
              />
            )}
            {tab.icon && <Icon name={tab.icon} size={22} color={selected ? "white" : "#078122"} />}
            <Label style={[hero.tabLabel, selected && { color: "white" }]}>{tab.label}</Label>
          </Pressable>
        );
      })}
    </View>
  );
}

export function ShellButton({
  label, onPress, primary = false, disabled = false, selected, icon,
}: {
  label: string; onPress: () => void; primary?: boolean; disabled?: boolean; selected?: boolean; icon?: IconName;
}) {
  const { locale } = useLocale();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={translate(label, locale)}
      accessibilityState={{ disabled, selected }}
      aria-pressed={selected}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        shell.button, { flexDirection: locale === "en" ? "row" : "row-reverse" },
        (selected || primary) && shell.buttonPrimary, (disabled || pressed) && { opacity: 0.55 },
      ]}
    >
      {icon && <Icon name={icon} size={19} color={selected || primary ? "white" : ink} />}
      <Label style={[shell.buttonText, (selected || primary) && { color: "white" }]}>{label}</Label>
    </Pressable>
  );
}

export function ShellHeader({ title, onBack }: { title: string; onBack: () => void }) {
  const { locale } = useLocale();
  return (
    <View style={[shell.heading, { flexDirection: locale === "en" ? "row" : "row-reverse" }]}>
      <ShellButton label="Go back" icon={locale === "en" ? "arrow-left" : "arrow-right"} onPress={onBack} />
      <Label accessibilityRole="header" style={shell.title}>{title}</Label>
    </View>
  );
}

export function ShellCard({ children }: { children: React.ReactNode }) {
  return <View style={shell.card}>{children}</View>;
}
export function ShellTitle({ children }: { children: string }) {
  return <Label accessibilityRole="header" style={shell.subtitle}>{children}</Label>;
}

export function ShellError({ label = "Service unavailable.", retry }: { label?: string; retry?: () => void }) {
  return (
    <View style={{ gap: 8 }}>
      <Label accessibilityRole="alert" style={shell.error}>{label}</Label>
      {retry && <ShellButton label="Retry" onPress={retry} />}
    </View>
  );
}

export function ShellInput({
  label, value, onChangeText, ...props
}: React.ComponentProps<typeof TextInput> & { label: string; value: string }) {
  const { locale } = useLocale();
  const ltr = locale === "en" || props.keyboardType === "email-address" || props.keyboardType === "decimal-pad" ||
    props.secureTextEntry || props.textContentType === "password" || label === "Start date (YYYY-MM-DD)";
  return (
    <View style={{ gap: 6 }}>
      <Label style={shell.inputLabel}>{label}</Label>
      <TextInput
        {...props}
        accessibilityLabel={translate(label, locale)}
        value={value}
        onChangeText={onChangeText}
        style={[shell.input, {
          writingDirection: ltr ? "ltr" : "rtl",
          textAlign: ltr ? "left" : "right",
          fontFamily: ltr ? "Inter_400Regular" : arabicFont(),
        }]}
      />
    </View>
  );
}

const WELCOME_TEXT = {
  ur: "حق میرا میں خوش آمدید!",
  pa: "حق میرا وچ جی آیاں نوں!",
  en: "Welcome to HaqMera!",
} as const;
const welcomeSpoken = new Set<string>();

/** Spoken welcome before sign-in: pre-recorded clips, so no account or AI call is needed. */
export function WelcomeVoice() {
  const { locale } = useLocale();
  const [playing, setPlaying] = useState(false);
  const player = useRef<HTMLAudioElement | null>(null);
  const stop = useCallback(() => {
    if (player.current) {
      player.current.onended = null;
      player.current.pause();
      player.current = null;
    }
    setPlaying(false);
  }, []);
  const play = useCallback(() => {
    stop();
    if (typeof Audio === "undefined") return;
    const audio = sharedAudio();
    audio.pause();
    audio.src = `/voice/welcome-${locale}.mp3`;
    player.current = audio;
    audio.onended = () => { if (player.current === audio) stop(); };
    setPlaying(true);
    audio.play().catch(() => { if (player.current === audio) stop(); });
  }, [locale, stop]);
  useEffect(() => {
    if (!welcomeSpoken.has(locale)) {
      welcomeSpoken.add(locale);
      play();
    }
    return stop;
  }, [locale, play, stop]);
  return (
    <View style={[shell.welcomeVoice, locale !== "en" && { flexDirection: "row-reverse" }]} testID="welcome-voice">
      <Label translateContent={false} style={shell.welcomeGreeting}>{WELCOME_TEXT[locale]}</Label>
      <Tap label={playing ? "Stop" : "Listen"} onPress={playing ? stop : play} style={shell.welcomeAudio}>
        <Icon name={playing ? "stop" : "volume-high"} size={20} />
      </Tap>
    </View>
  );
}

export function LoginScreen({ onBack, registerFirst, notice, minHeight }: {
  onBack: () => void; registerFirst: boolean; notice?: string; minHeight?: number;
}) {
  const auth = useAuth();
  const [mode, setMode] = useState<"login" | "register" | "reset">(registerFirst ? "register" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const [resetRequested, setResetRequested] = useState(false);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const label = mode === "login" ? "Sign in" : mode === "register" ? "Create account" : "Send password reset";

  async function signInLocal() {
    if (busy) return;
    setBusy(true);
    setIssue("");
    try {
      await auth.loginLocal(password);
    } catch {
      if (alive.current) setIssue("The local token was rejected or the API is unavailable.");
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  if (LOCAL_DEV_LOGIN) return (
    <HeroFrame title="Local development sign-in" subtitle="Use a token minted by your local HaqMera backend."
      icon="account-plus" minHeight={minHeight} onBack={busy ? () => undefined : onBack}>
      <ShellCard>
        <ShellInput label="Development token" value={password} onChangeText={setPassword} secureTextEntry
          autoCapitalize="none" autoCorrect={false} editable={!busy} maxLength={4096} />
        {!!issue && <ShellError label={issue} />}
        <ShellButton label="Sign in locally" onPress={() => void signInLocal()} primary disabled={busy || !password.trim()} />
      </ShellCard>
    </HeroFrame>
  );

  function choose(next: typeof mode) {
    setMode(next);
    setIssue("");
    setPassword("");
    setResetRequested(false);
  }

  async function submit() {
    if (busy) return;
    setResetRequested(false);
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) return setIssue("auth_invalid_email");
    if (mode === "register" && password.length < 6) return setIssue("auth_weak_password");
    if (mode === "login" && !password) return setIssue("Enter your password.");
    setBusy(true);
    setIssue("");
    try {
      if (mode === "reset") {
        await auth.resetPassword(email);
        if (alive.current) setResetRequested(true);
      } else {
        await auth[mode](email, password);
      }
    } catch (error) {
      if (!alive.current) return;
      if (mode === "reset" && error instanceof AuthError && error.code === "EMAIL_NOT_FOUND") setResetRequested(true);
      else setIssue(authErrorKey(error instanceof AuthError ? error.code : ""));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <HeroFrame
      title="Login / Register"
      icon="account-plus"
      compact
      minHeight={minHeight}
      onBack={busy ? () => undefined : onBack}
    >
      <WelcomeVoice />
      {!!notice && <Label style={{ fontFamily: "Inter_600SemiBold" }}>{notice}</Label>}
      <View style={[shell.card, shell.authCard]}>
        <ShellTitle>{label}</ShellTitle>
        <ShellInput label="Email address" value={email} onChangeText={setEmail} keyboardType="email-address"
          autoComplete="email" autoCapitalize="none" autoCorrect={false} maxLength={254} editable={!busy} />
        {mode !== "reset" && (
          <ShellInput label="Password" value={password} onChangeText={setPassword} secureTextEntry
            autoComplete={mode === "register" ? "new-password" : "current-password"} maxLength={256}
            editable={!busy} onSubmitEditing={() => void submit()} />
        )}
        {!!issue && <ShellError label={issue} />}
        {resetRequested && <Label accessibilityLiveRegion="polite">If this address can receive a reset email, check your inbox.</Label>}
        <ShellButton label={busy ? "Please wait…" : label} onPress={() => void submit()} primary disabled={busy} />
        {mode !== "login" && <ShellButton label="Back to sign in" onPress={() => choose("login")} disabled={busy} />}
        {mode === "login" && <ShellButton label="Create account" onPress={() => choose("register")} disabled={busy} />}
        {mode === "login" && <ShellButton label="Forgot password?" onPress={() => choose("reset")} disabled={busy} />}
      </View>
    </HeroFrame>
  );
}

export function useAutomaticVoiceReplies() {
  const { preferenceValue } = useWorkspace();
  const voice = useRemote(getVoicePreferences);
  return preferenceValue?.quiet_mode === false && voice.state === "ready" &&
    voice.data?.preferences?.quiet_mode !== true && voice.data?.autoplay !== false;
}

export type SpeechPlayback = { stop: () => void };

export function SpeechButton({ source, label = "Listen", index, ref, autoPlay = false, allowAutoplay = true, fallbackText }: {
  source: SpeechSource; label?: string; index?: number; ref?: React.Ref<SpeechPlayback>;
  autoPlay?: object | false; allowAutoplay?: boolean; fallbackText?: string;
}) {
  const { locale } = useLocale();
  const { preferenceValue } = useWorkspace();
  const [state, setState] = useState<"idle" | "loading" | "ready" | "playing">("idle");
  const [issue, setIssue] = useState(false);
  const canSpeak = preferenceValue?.quiet_mode === false &&
    typeof Audio !== "undefined";
  const request = useRef<AbortController | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const autoStarted = useRef<object | false>(false);
  const dispose = useCallback(() => {
    request.current?.abort();
    request.current = null;
    if (player.current) {
      player.current.onended = null;
      player.current.pause();
      player.current.removeAttribute("src");
      player.current = null;
    }
  }, []);
  const stop = useCallback(() => {
    autoStarted.current = autoPlay;
    dispose();
    setState("idle");
  }, [autoPlay, dispose]);
  useImperativeHandle(ref, () => ({ stop }), [stop]);
  useEffect(() => {
    autoStarted.current = false;
    setState("idle");
    setIssue(false);
    return dispose;
  }, [dispose, fallbackText, index, locale, source]);
  useEffect(() => {
    if (!canSpeak) { dispose(); setState("idle"); }
  }, [canSpeak, dispose]);
  useEffect(() => {
    const subscription = AppState.addEventListener("change", (next) => {
      if (next !== "active") { dispose(); setState("idle"); }
    });
    return () => { subscription.remove(); dispose(); };
  }, [dispose]);

  const listen = useCallback(async () => {
    if (request.current || !canSpeak) return;
    setIssue(false);
    if (!player.current) {
      const active = new AbortController();
      request.current = active;
      setState("loading");
      try {
        // Tour steps and fixed prompts play from the pre-recorded voice bank when every sentence is in it.
        const recorded = fallbackText
          ? await Promise.all(bankSentences(fallbackText).map((part) => bankClip(part, locale)))
          : [];
        if (active.signal.aborted) return;
        if (recorded.length && recorded.every(Boolean)) {
          const clips = recorded as string[];
          let position = 0;
          const element = new Audio(clips[0]);
          element.onended = () => {
            position += 1;
            if (player.current !== element) return;
            if (position < clips.length) {
              element.src = clips[position]!;
              void element.play().catch(() => setState("ready"));
            } else {
              position = 0;
              element.src = clips[0]!;
              setState("ready");
            }
          };
          player.current = element;
        } else {
          const audio = await getSpeech(source, active.signal, index);
          if (active.signal.aborted) return;
          if (!audio.audio_base64) throw new Error("empty audio");
          player.current = new Audio(`data:${audio.mime_type};base64,${audio.audio_base64}`);
          player.current.onended = () => setState("ready");
        }
      } catch {
        if (!active.signal.aborted && fallbackText) {
          setState("playing");
          try {
            await playReply({ text: fallbackText, locale }, active.signal);
          } catch {
            if (!active.signal.aborted) setIssue(true);
          }
        } else if (!active.signal.aborted) {
          setIssue(true);
        }
        if (!active.signal.aborted) setState("idle");
        return;
      } finally {
        if (request.current === active) request.current = null;
      }
    }
    const audio = player.current;
    if (!audio) return;
    try {
      await audio.play();
      if (player.current === audio && !audio.ended) setState("playing");
    } catch (error) {
      if (player.current !== audio) return;
      if ((error as Error).name === "NotAllowedError") setState("ready");
      else { dispose(); setIssue(true); setState("idle"); }
    }
  }, [canSpeak, dispose, fallbackText, index, locale, source]);
  useEffect(() => {
    if (!autoPlay || !allowAutoplay || !canSpeak || autoStarted.current === autoPlay) return;
    autoStarted.current = autoPlay;
    dispose();
    void listen();
  }, [allowAutoplay, autoPlay, canSpeak, dispose, listen]);

  if (!canSpeak) return null;
  return (
    <>
      <ShellButton
        label={state === "playing" ? "Stop playback" : state === "loading" ? "Loading audio…" : state === "ready" ? "Tap to play audio" : label}
        icon="volume-high" disabled={state === "loading"}
        onPress={state === "playing" ? stop : () => void listen()}
      />
      {issue && <ShellError label="Audio is unavailable. The text is still available." />}
    </>
  );
}

const shell = StyleSheet.create({
  screen: { padding: 18, paddingBottom: 30, gap: 14 },
  heading: { alignItems: "center", gap: 10 },
  title: { flex: 1, fontFamily: bold, fontSize: 22, letterSpacing: -0.8 },
  subtitle: { fontFamily: bold, fontSize: 17, letterSpacing: -0.6 },
  card: {
    backgroundColor: "#fffdf9", borderRadius: 18, borderWidth: 0.9,
    borderColor: "#ffffff", padding: 15, gap: 10, boxShadow: "0px 4px 10px #44322318",
  },
  authCard: { paddingVertical: 12, gap: 8 },
  welcomeVoice: {
    flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 5, paddingHorizontal: 12,
    backgroundColor: "#fffdf9", borderRadius: 18, borderWidth: 0.9, borderColor: "#ffffff",
  },
  welcomeGreeting: { flex: 1, fontFamily: bold, color: "#07512c" },
  welcomeAudio: {
    width: 44, height: 44, borderRadius: 22, backgroundColor: "#eef5e2", borderWidth: 0.7,
    borderColor: "#d5e3c1", alignItems: "center", justifyContent: "center",
  },
  button: {
    alignItems: "center", justifyContent: "center", gap: 7, minHeight: 44,
    paddingHorizontal: 14, paddingVertical: 7, borderRadius: 22, backgroundColor: "#eef5e2",
    borderWidth: 0.7, borderColor: "#d5e3c1",
  },
  buttonPrimary: { backgroundColor: "#06622d", borderColor: "#06622d", boxShadow: "0px 3px 6px #285e2a2a" },
  buttonText: { flexShrink: 1, fontFamily: bold, textAlign: "center", letterSpacing: -0.3 },
  inputLabel: { fontFamily: bold, fontSize: 13 },
  input: {
    minHeight: 46, borderColor: "#dedbd7", borderWidth: 1, borderRadius: 14,
    paddingHorizontal: 12, paddingVertical: 7, color: ink, fontSize: 16, backgroundColor: "#ffffff",
  },
  error: { color: "#9d2019", fontFamily: bold },
});
const hero = StyleSheet.create({
  header: { height: 192 },
  compactHeader: { height: 150 },
  brand: { position: "absolute", top: 10, left: 0, right: 0, alignItems: "center" },
  back: {
    position: "absolute", left: 17, top: 26, zIndex: 1, width: 44, height: 44, borderRadius: 22,
    backgroundColor: "#fffdfb", alignItems: "center", justifyContent: "center", boxShadow: "0px 2px 4px #68533822",
  },
  artClip: { position: "absolute", left: -10, top: 52, width: 170, height: 124, overflow: "hidden" },
  workerArt: { position: "absolute", top: -8, left: -4, width: 180, height: 186 },
  welcomeArt: { position: "absolute", top: 0, left: -40, width: 250, height: 150 },
  compactArtClip: { top: 43, width: 140, height: 90 },
  compactArt: { top: -6, left: 0, width: 146, height: 151 },
  copy: { position: "absolute", left: 164, right: 14, top: 74 },
  compactCopy: { left: 137, top: 60 },
  titleRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  title: { flex: 1, fontFamily: bold, fontSize: 21, letterSpacing: -0.8, color: ink },
  subtitle: { fontSize: 10.6, lineHeight: 14, color: "#343b37", marginTop: 5 },
  content: { paddingHorizontal: 14, paddingTop: 8, gap: 12 },
  compactContent: { gap: 8 },
  tabs: { flexDirection: "row", gap: 8 },
  tab: {
    flex: 1, minHeight: 64, borderRadius: 15, alignItems: "center", justifyContent: "center", gap: 4,
    padding: 6, backgroundColor: "#f6faef", borderWidth: 0.9, borderColor: "#fff", boxShadow: "0px 3px 7px #5a4a3218",
  },
  tabSelected: { backgroundColor: "#05832f" },
  tabLabel: { fontFamily: bold, fontSize: 12, textAlign: "center", color: ink },
});

type AssistantScreenProps = {
  height: number;
  viewportHeight: number;
  onBack: () => void;
};

export function AssistantScreen({ height, viewportHeight, onBack }: AssistantScreenProps) {
  const { status, session } = useAuth();
  const { locale: language } = useLocale();
  if (status === "signed_in" && session) {
    return <AssistantConversation key={session.uid + language} height={height} viewportHeight={viewportHeight} onBack={onBack} />;
  }
  return (
    <>
      <NewBackground height={height} />
      <View style={n.callHeader}>
        <SmallVoiceButton label="back" language={language} onPress={onBack} />
        <Brand />
      </View>
      <View style={[n.messages, { top: height * 0.42 }]}>
        <VoiceLabel language={language} live>
          {voiceCopy(language, status === "loading" ? "loading" : "signIn")}
        </VoiceLabel>
      </View>
    </>
  );
}

function CallTimer({ running, label }: { running: boolean; label: string }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, [running]);
  const text = `${String(Math.floor(elapsed / 60)).padStart(2, "0")}:${String(elapsed % 60).padStart(2, "0")}`;
  return (
    <View accessible accessibilityLabel={`${label} ${text}`} style={n.duration}>
      <Icon name="phone" size={15} />
      <Text style={{ fontFamily: bold, fontSize: 16, color: ink, fontVariant: ["tabular-nums"] }}>{text}</Text>
    </View>
  );
}

function AssistantConversation({ height, viewportHeight, onBack }: AssistantScreenProps) {
  const { locale: language } = useLocale();
  const { session } = useAuth();
  const rtl = language !== "en";
  const t = (key: VoiceCopy) => voiceCopy(language, key);
  const [state, setState] = useState(initialVoiceState);
  const [panel, setPanel] = useState<"text" | "settings" | null>(null);
  const { width } = useWindowDimensions();
  const [visualHeight, setVisualHeight] = useState<number>();
  const [message, setMessage] = useState("");
  const [pickerError, setPickerError] = useState(false);
  const controller = useRef<VoiceAssistant | null>(null);
  const sessionRef = useRef(session);
  sessionRef.current = session;
  const transcript = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const pickerOpen = useRef(false);
  const owner = session?.uid;
  useEffect(() => {
    if (!owner) return;
    const assistant = new VoiceAssistant(language, owner, () => sessionRef.current, setState);
    controller.current = assistant;
    void assistant.preferences();
    const disconnect = () => assistant.offline();
    if (Platform.OS === "web") {
      window.addEventListener("offline", disconnect);
      window.addEventListener("pagehide", disconnect);
    }
    return () => {
      controller.current = null;
      assistant.dispose();
      if (Platform.OS === "web") {
        window.removeEventListener("offline", disconnect);
        window.removeEventListener("pagehide", disconnect);
      }
    };
  }, [language, owner]);
  useEffect(() => {
    const viewport = Platform.OS === "web" ? window.visualViewport : undefined;
    if (!viewport || panel !== "text") return;
    // Web keyboards can shrink the visual viewport without resizing the scaled app canvas.
    const read = () => setVisualHeight(viewport.scale === 1 ? viewport.height : undefined);
    read();
    viewport.addEventListener("resize", read);
    return () => viewport.removeEventListener("resize", read);
  }, [panel]);

  async function send() {
    const assistant = controller.current;
    if (await assistant?.sendText(message)) {
      if (controller.current === assistant) setMessage((draft) => draft.trim() === message.trim() ? "" : draft);
    }
  }

  async function pickDocument() {
    const assistant = controller.current;
    if (!assistant || pickerOpen.current || state.document?.uploading) return;
    pickerOpen.current = true;
    setPickerError(false);
    try {
      const result = await DocumentPicker.getDocumentAsync({ type: evidenceTypes, copyToCacheDirectory: false });
      const file = result.assets?.[0];
      if (!result.canceled && file && controller.current === assistant) {
        const mimeType = file.mimeType || file.file?.type || "";
        if (Platform.OS === "web" && file.file && file.uri.startsWith("blob:")) URL.revokeObjectURL(file.uri);
        assistant.chooseDocument({ name: file.name, uri: file.uri, mimeType, file: file.file, size: file.size });
      }
    } catch {
      if (controller.current === assistant) setPickerError(true);
    } finally {
      pickerOpen.current = false;
    }
  }

  function togglePanel(next: "text" | "settings") {
    if (next === "text" && panel !== "text") controller.current?.pauseForText();
    setPanel(panel === next ? null : next);
  }

  const micLabel = state.mic ? "stopMic" : "speak";
  const muteLabel = state.muted ? "unmute" : "mute";
  // The approved call layout keeps its position in every language; text runs right-to-left inside each element.
  const align = rtl ? "row-reverse" : "row";
  const showSettings = panel === "settings";
  const showText = panel === "text";
  const scale = Math.min(width, 520) / 390;
  const visibleHeight = visualHeight === undefined ? viewportHeight : Math.min(viewportHeight, visualHeight / scale);
  const settings = state.preferences;
  const loading = !settings && !state.preferencesError;
  const connected = ["connected", "listening", "speaking", "recording"].includes(state.status);
  const prefsButtonsDisabled = !settings || state.savingPreferences;
  const playbackDisabled = state.quiet || state.muted || state.experimentalPlaybackBlocked;
  const currentDocument = state.document;
  const line = (id: number, source: "output" | "input", text: string) => ({ id, source, text });
  const tools = [
    { label: "text", icon: "message-text-outline", press: () => togglePanel("text"), selected: showText, disabled: false },
    { label: "upload", icon: "file-upload-outline", press: () => void pickDocument(), disabled: currentDocument?.uploading },
    { label: "repeat", icon: "refresh", press: () => void controller.current?.repeat(), disabled: playbackDisabled || !state.reply },
    { label: "interrupt", icon: "hand-back-right-outline", press: () => void controller.current?.interrupt(), disabled: state.status === "ending" },
  ] as const;

  return (
    <>
      <NewBackground height={height} />
      <Image source={require("./assets/call-landscape.png")} resizeMode="contain" accessible={false}
        style={{ position: "absolute", top: height * 0.075, width: 390, height: height * 0.23 }} />
      <Svg pointerEvents="none" width={390} height={height * 0.05} viewBox="0 0 390 80" preserveAspectRatio="none"
        style={{ position: "absolute", top: height * 0.24 }}>
        <Path d="M0 20 C130 85 220 85 325 35 Q360 10 390 19" fill="none" stroke="#c8dfa9" strokeWidth="22" opacity=".55" />
        <Path d="M265 50 C320 22 365 9 390 16" fill="none" stroke="#07933c" strokeWidth="8" />
        <Path d="M285 67 C335 36 370 30 390 36" fill="none" stroke="#ff9e38" strokeWidth="11" />
      </Svg>
      <View style={[n.callHeader, { flexDirection: align }]}>
        <VoiceButton label={t("back")} onPress={onBack} style={n.roundSmall} hitSlop={8}>
          <Icon name={rtl ? "arrow-right" : "arrow-left"} size={22} />
        </VoiceButton>
        <Brand />
        <VoiceButton label={t("settings")} onPress={() => togglePanel("settings")} style={n.roundSmall} selected={showSettings} hitSlop={8}>
          <Icon name="dots-horizontal" size={23} />
        </VoiceButton>
      </View>
      <View pointerEvents="none" style={[n.callPortraitArea, { top: height * 0.095, height: height * 0.2 }]}>
        <Waveform />
        <View style={n.callAvatarRing}>
          <Image source={avatar} style={n.callAvatar} accessible={false} />
          <View style={n.callWaveBadge}><Icon name="waveform" size={23} color="white" /></View>
        </View>
        <Waveform />
      </View>
      <View style={{ position: "absolute", top: height * 0.296, left: 14, right: 14, alignItems: "center" }}>
        <VoiceLabel language={language} style={[n.callTitle, rtl && { fontSize: 21 }]}>{t("assistant")}</VoiceLabel>
        <View style={n.callStatus}>
          <View style={[n.presenceDot, !connected && { backgroundColor: "#7b8679" }]} />
          <VoiceLabel language={language} live style={{ fontSize: 10.5 }}>{t(loading ? "loading" : state.status)}</VoiceLabel>
        </View>
        <CallTimer running={!loading && state.status !== "idle" && state.status !== "ending"} label={t("duration")} />
      </View>
      <View style={[n.messages, { top: height * 0.416, bottom: height * 0.276 + (showText ? 132 : 0), gap: 4 }]}>
        <ScrollView ref={transcript} keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 6, padding: 3 }}
          onContentSizeChange={() => transcript.current?.scrollToEnd({ animated: false })}>
          {!state.lines.length && !state.draftInput && !state.draftOutput && (
            <View style={[n.messageRow, { flexDirection: align }]}>
              <View style={n.messageAvatar}><Brand small /></View>
              <View style={n.bubble}>
                <VoiceLabel language={language} style={[voiceStyles.message, rtl && voiceStyles.messageRtl]}>{t("empty")}</VoiceLabel>
                <VoiceLabel language={language} style={[voiceStyles.message, rtl && voiceStyles.messageRtl, { color: "#4f5a50" }]}>{t("consent")}</VoiceLabel>
                {language === "pa" && <VoiceLabel language={language} style={[voiceStyles.message, voiceStyles.messageRtl]}>{t("experimental")}</VoiceLabel>}
              </View>
            </View>
          )}
          {[...state.lines, ...(state.draftInput ? [line(-1, "input", state.draftInput)] : []),
            ...(state.draftOutput ? [line(-2, "output", state.draftOutput)] : [])].map((entry) => (
            <View key={entry.id} style={[n.messageRow,
              { flexDirection: entry.source === "output" ? align : rtl ? "row" : "row-reverse" }]}>
              <View style={[n.messageAvatar, entry.source === "input" && { backgroundColor: "#edf4de" }]}>
                {entry.source === "output" ? <Brand small /> : <Icon name="account" size={21} />}
              </View>
              <View style={[n.bubble, entry.source === "input" && n.userBubble]}>
                <TranscriptText line={entry} language={language} />
              </View>
            </View>
          ))}
          {state.review.map((review) => (
            <Proposal key={review.id} review={review} language={language}
              onDecision={(approved) => void controller.current?.decide(review.id, approved)} />
          ))}
          {state.notice && (
            <View style={voiceStyles.card}>
              <VoiceLabel language={language} live style={voiceStyles.body}>{t(state.notice.key)}</VoiceLabel>
              {state.notice.retry && <SmallVoiceButton label="retry" language={language} onPress={state.notice.retry} />}
            </View>
          )}
          {state.retryRecording && (
            <View style={voiceStyles.row}>
              <SmallVoiceButton label="retryTurn" language={language} onPress={() => void controller.current?.sendRecording()} />
              <SmallVoiceButton label="discard" language={language} onPress={() => controller.current?.discardRecording()} />
            </View>
          )}
          {pickerError && (
            <View style={voiceStyles.card}>
              <VoiceLabel language={language} live style={voiceStyles.body}>{t("unavailable")}</VoiceLabel>
              <SmallVoiceButton label="retry" language={language} onPress={() => void pickDocument()} />
            </View>
          )}
          {state.uploadNotice && <VoiceLabel language={language} live style={voiceStyles.body}>{t(state.uploadNotice)}</VoiceLabel>}
          {currentDocument && (
            <View style={voiceStyles.card}>
              <VoiceLabel language={language} style={voiceStyles.body}>{currentDocument.file.name}</VoiceLabel>
              {currentDocument.uploading && <VoiceLabel language={language} live>{t("uploading")}</VoiceLabel>}
              {currentDocument.error && <VoiceLabel language={language} live>{t(currentDocument.error)}</VoiceLabel>}
              <View style={voiceStyles.row}>
                <SmallVoiceButton label="cancelUpload" language={language} onPress={() => controller.current?.cancelUpload()} />
                <SmallVoiceButton label={currentDocument.error ? "retryUpload" : "sendDocument"} language={language}
                  disabled={currentDocument.uploading} primary onPress={() => void controller.current?.upload()} />
              </View>
            </View>
          )}
          {state.more && <SmallVoiceButton label="moreAudio" language={language} disabled={playbackDisabled}
            onPress={() => void controller.current?.repeat(true)} />}
        </ScrollView>
      </View>
      <View style={[n.callControls, { top: height * 0.738, flexDirection: align }]}>
        <View style={n.controlColumn}>
          <VoiceButton label={t(muteLabel)} onPress={() => controller.current?.toggleMute()}
            style={n.roundControl} selected={state.muted}>
            <Icon name={state.muted ? "volume-off" : "volume-high"} size={27} />
          </VoiceButton>
          <VoiceLabel language={language} style={n.controlLabel}>{t(state.muted ? "unmuteShort" : "muteShort")}</VoiceLabel>
        </View>
        <View style={n.controlColumn}>
          <VoiceButton label={t(micLabel)} onPress={() => {
            setPanel(null);
            void controller.current?.microphone();
          }} style={n.speakControl} disabled={state.busy || state.retryRecording ||
            (state.mode === "turn" && state.review.some((item) => item.voice && (item.busy || item.decision)))}>
            <LinearGradient colors={["#0cce26", "#008a28", "#005a25"]} style={StyleSheet.absoluteFill} />
            <Icon name={state.mic ? "stop" : "microphone"} size={44} color="white" />
          </VoiceButton>
          <VoiceLabel language={language} style={[n.controlLabel, { fontFamily: rtl ? arabicFont("Inter_700Bold") : bold, fontWeight: "700" }]}>
            {t(state.mic ? "stopShort" : "speakShort")}</VoiceLabel>
        </View>
        <View style={n.controlColumn}>
          <VoiceButton label={t("end")} onPress={() => void controller.current?.end()}
            style={[n.roundControl, { backgroundColor: "#b52622" }]}
            disabled={state.status === "ending" || state.review.some((item) => item.busy)}>
            <Icon name="phone-hangup" size={27} color="white" />
          </VoiceButton>
          <VoiceLabel language={language} style={n.controlLabel}>{t("end")}</VoiceLabel>
        </View>
      </View>
      <View style={[n.callTools, { top: height * 0.878, flexDirection: align }]}>
        {tools.map((tool) => (
          <VoiceButton key={tool.label} label={t(tool.label)} onPress={tool.press} style={n.callTool}
            disabled={tool.disabled} selected={"selected" in tool ? tool.selected : undefined}>
            <Icon name={tool.icon} size={20} />
            <VoiceLabel language={language} style={[n.callToolLabel, rtl && { lineHeight: 15 }]}>
              {t(tool.label === "upload" ? "uploadShort" : tool.label)}</VoiceLabel>
          </VoiceButton>
        ))}
      </View>
      {showSettings && (
        <View style={[n.composer, { top: height * 0.376, direction: rtl ? "rtl" : "ltr" }]}>
          <VoiceLabel language={language} style={voiceStyles.heading}>{t("settings")}</VoiceLabel>
          <View style={voiceStyles.row}>
            <SmallVoiceButton label="quiet" language={language} selected={settings?.preferences.quiet_mode}
              disabled={prefsButtonsDisabled} onPress={() => void controller.current?.preferences({ quiet_mode: !settings?.preferences.quiet_mode })} />
            <SmallVoiceButton label="autoplay" language={language} selected={settings?.autoplay}
              disabled={prefsButtonsDisabled} onPress={() => void controller.current?.preferences({ autoplay: !settings?.autoplay })} />
            <SmallVoiceButton label="resume" language={language} selected={state.resume}
              onPress={() => controller.current?.setResume(!state.resume)} />
            {language === "pa" && <SmallVoiceButton label="punjabiAudio" language={language} selected={state.experimental}
              onPress={() => controller.current?.setExperimental(!state.experimental)} />}
          </View>
          <VoiceLabel language={language} style={voiceStyles.body}>{t("resumeDetail")}</VoiceLabel>
          {state.savingPreferences && <VoiceLabel language={language} live>{t("loading")}</VoiceLabel>}
          {state.preferencesError && (
            <>
              <VoiceLabel language={language} live>{t(state.notice?.key ?? "prefsError")}</VoiceLabel>
              <SmallVoiceButton label="retry" language={language}
                onPress={state.notice?.retry ?? (() => void controller.current?.preferences())} />
            </>
          )}
          <SmallVoiceButton label="close" language={language} onPress={() => setPanel(null)} />
        </View>
      )}
      {showText && (
        <View style={[n.composer, { bottom: Math.max(height * 0.272, height - visibleHeight + 12), direction: rtl ? "rtl" : "ltr" }]}>
          <TextInput accessibilityLabel={t("input")} placeholder={t("input")}
            value={message} onChangeText={setMessage} autoFocus autoComplete="off"
            style={[n.messageInput, rtl && { fontFamily: arabicFont(), textAlign: "right", writingDirection: "rtl" }]}
            maxLength={4000} onSubmitEditing={() => void send()} />
          <View style={[voiceStyles.row, { justifyContent: "space-between" }]}>
            <SmallVoiceButton label="close" language={language} onPress={() => setPanel(null)} />
            <SmallVoiceButton label="send" language={language} primary
              disabled={!message.trim() || state.busy} onPress={() => void send()} />
          </View>
        </View>
      )}
    </>
  );
}

const n = StyleSheet.create({
  skip: {
    position: "absolute",
    right: 18,
    minHeight: 48,
    paddingHorizontal: 11,
    borderRadius: 20,
    backgroundColor: "#ffffffeb",
    borderWidth: 0.7,
    borderColor: "white",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
    boxShadow: "0px 2px 4px #31668c22",
  },
  skipLabel: { fontFamily: bold, fontSize: 11, color: "#060a08" },
  welcomeTitle: {
    fontFamily: bold,
    fontSize: 24,
    letterSpacing: -1.1,
    color: "#080a08",
  },
  orangeUnderline: {
    height: 4,
    width: 82,
    backgroundColor: "#ff7d1a",
    borderTopLeftRadius: 70,
    borderTopRightRadius: 70,
    alignSelf: "flex-end",
    marginTop: 4,
  },
  welcomeAssistant: {
    position: "absolute",
    left: 15,
    right: 15,
    borderRadius: 25,
    backgroundColor: "#fffaf6bf",
    borderWidth: 0.8,
    borderColor: "white",
    boxShadow: "0px 5px 9px #6846321c",
  },
  womanPortrait: {
    position: "absolute",
    left: 14,
    top: 9,
    width: 86,
    height: 86,
  },
  assistantBadge: {
    alignSelf: "flex-start",
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
    borderRadius: 12,
    paddingRight: 8,
    backgroundColor: "#fff7ee",
    boxShadow: "0px 1px 1px #665b4428",
  },
  presenceHalo: {
    width: 13,
    height: 13,
    borderRadius: 7,
    backgroundColor: "#d7f0af",
    alignItems: "center",
    justifyContent: "center",
  },
  presenceDot: {
    width: 7,
    height: 7,
    borderRadius: 5,
    backgroundColor: "#1cbb19",
  },
  assistantName: { fontFamily: bold, fontSize: 10, letterSpacing: -0.4 },
  selectTitle: {
    fontFamily: bold,
    fontSize: 17.5,
    letterSpacing: -0.8,
    color: "#080b08",
    marginTop: 12,
  },
  languageRow: {
    position: "absolute",
    left: 16,
    right: 16,
    flexDirection: "row",
    gap: 10,
  },
  languageOption: {
    flex: 1,
    borderRadius: 23,
    backgroundColor: "#fffaf5b3",
    borderWidth: 0.8,
    borderColor: "white",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 4px 6px #6846321a",
    overflow: "visible",
  },
  selectedLanguage: {
    backgroundColor: "#006626",
    borderColor: "#a9f332",
    borderWidth: 3,
    boxShadow: "0px 4px 9px #7eb5413b",
  },
  languageGlyph: { fontFamily: bold, fontSize: 30, lineHeight: 38 },
  languageLabel: { fontFamily: bold, fontSize: 15, letterSpacing: -0.6 },
  selectedTick: {
    position: "absolute",
    right: -3,
    top: -7,
    width: 24,
    height: 24,
    borderRadius: 13,
    borderWidth: 1.5,
    borderColor: "white",
    backgroundColor: "#079b31",
    alignItems: "center",
    justifyContent: "center",
  },
  login: {
    position: "absolute",
    left: 43,
    right: 43,
    borderRadius: 30,
    overflow: "hidden",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
    boxShadow: "0px 5px 8px #376b2c2d",
    borderWidth: 0.7,
    borderColor: "white",
  },
  loginLabel: {
    fontFamily: bold,
    fontSize: 18,
    color: "white",
    letterSpacing: -0.4,
  },
  callHeader: {
    position: "absolute",
    left: 17,
    right: 17,
    top: 22,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  roundSmall: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: "#ffffffd9",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 2px 3px #55452d20",
  },
  callPortraitArea: {
    position: "absolute",
    left: 84,
    right: 84,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 9,
  },
  callAvatarRing: {
    width: 126,
    height: 126,
    borderRadius: 65,
    padding: 4,
    borderWidth: 3,
    borderColor: "#078a38",
    backgroundColor: "#fffcf4",
  },
  callAvatar: { width: "100%", height: "100%", borderRadius: 60 },
  callWaveBadge: {
    position: "absolute",
    bottom: 1,
    right: -3,
    width: 38,
    height: 38,
    borderRadius: 20,
    borderWidth: 2,
    borderColor: "white",
    backgroundColor: "#069a2a",
    alignItems: "center",
    justifyContent: "center",
  },
  callTitle: { fontFamily: bold, fontSize: 18, letterSpacing: -0.6 },
  callStatus: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderRadius: 14,
    backgroundColor: "#e9f5d7",
    borderWidth: 0.5,
    borderColor: "#d2e8bd",
    paddingHorizontal: 9,
    paddingVertical: 2,
    marginTop: 3,
  },
  messages: { position: "absolute", left: 19, right: 17, gap: 7 },
  messageRow: { flexDirection: "row", alignItems: "center", gap: 7 },
  messageAvatar: {
    width: 30,
    height: 30,
    borderRadius: 16,
    backgroundColor: "#fffdf7",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 2px 3px #55452d22",
  },
  bubble: {
    flex: 1,
    backgroundColor: "#ffffffbb",
    borderWidth: 0.6,
    borderColor: "white",
    borderRadius: 18,
    paddingHorizontal: 13,
    paddingVertical: 7,
    boxShadow: "0px 2px 3px #55452d22",
  },
  userBubble: {
    backgroundColor: "#e8f2d6",
    maxWidth: 278,
    borderColor: "#dfebd0",
  },
  callControls: {
    position: "absolute",
    left: 58,
    right: 57,
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  controlColumn: { alignItems: "center", gap: 5, minWidth: 65 },
  roundControl: {
    width: 48,
    height: 48,
    borderRadius: 25,
    backgroundColor: "#fffcf5",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 3px 5px #55452d20",
    borderWidth: 0.7,
    borderColor: "white",
  },
  speakControl: {
    width: 69,
    height: 69,
    borderRadius: 36,
    overflow: "hidden",
    borderWidth: 3,
    borderColor: "white",
    outlineColor: "#e5eccd",
    outlineWidth: 5,
    outlineStyle: "solid",
    alignItems: "center",
    justifyContent: "center",
  },
  controlLabel: { fontSize: 10.5, color: "#080d08" },
  callTools: {
    position: "absolute",
    left: 33,
    right: 33,
    flexDirection: "row",
    gap: 8,
  },
  callTool: {
    flex: 1,
    minWidth: 0,
    minHeight: 48,
    paddingHorizontal: 3,
    borderRadius: 23,
    backgroundColor: "#fffcf6d9",
    borderWidth: 0.7,
    borderColor: "white",
    alignItems: "center",
    justifyContent: "center",
    gap: 3,
    boxShadow: "0px 3px 5px #55452d20",
  },
  callToolLabel: { width: "100%", fontSize: 9.3, color: "#080d08", textAlign: "center" },
  duration: {
    flexDirection: "row",
    alignItems: "center",
    gap: 9,
    paddingHorizontal: 13,
    paddingVertical: 3,
    borderRadius: 20,
    backgroundColor: "#ffffffe0",
    boxShadow: "0px 1px 3px #48682f30",
    marginTop: 5,
  },
  composer: {
    position: "absolute",
    left: 28,
    right: 28,
    zIndex: 5,
    padding: 14,
    borderRadius: 18,
    backgroundColor: "#fffaf4",
    boxShadow: "0px 3px 16px #19361c55",
    gap: 7,
  },
  messageInput: {
    fontFamily: "Inter_400Regular",
    fontSize: 14,
    borderWidth: 1,
    borderColor: "#c5d5bc",
    padding: 9,
    borderRadius: 9,
    color: ink,
  },
});
