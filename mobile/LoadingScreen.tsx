import React, { useEffect, useRef, useState } from "react";
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Platform,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import Svg, {
  Circle,
  Defs,
  LinearGradient,
  Path,
  Stop,
} from "react-native-svg";
import { localeTag, translate, type Locale } from "./locale";

/** Font-independent so the branded screen can render while fonts are loading. */
export function JusticeMark({ pale = false, locale = "ur" }: { pale?: boolean; locale?: Locale }) {
  return (
    <Svg
      width="100%"
      height="100%"
      viewBox="0 0 200 180"
      accessibilityLabel={pale ? undefined : translate("HaqMera scales of justice", locale)}
      accessible={!pale}
    >
      <Defs>
        <LinearGradient id="justice-green">
          <Stop stopColor="#00845b" />
          <Stop offset="1" stopColor="#004c30" />
        </LinearGradient>
      </Defs>
      <Circle cx="100" cy="17" r="8" fill="url(#justice-green)" />
      <Path
        d="M93 29 Q100 23 107 29 L110 51 L106 122 Q107 139 120 144 Q132 148 133 154 H67 Q69 146 81 144 Q94 139 94 122 L90 51Z"
        fill="url(#justice-green)"
      />
      <Path
        d="M99 40 Q86 28 66 39 Q43 52 31 46 M101 40 Q114 28 134 39 Q157 52 169 46"
        stroke="url(#justice-green)"
        strokeWidth="7"
        fill="none"
        strokeLinecap="round"
      />
      <Circle cx="31" cy="46" r="6" fill="#00653e" />
      <Circle cx="169" cy="46" r="6" fill="#00653e" />
      <Path
        d="M31 48 L2 109 H60Z M169 48 L140 109 H198Z"
        fill="none"
        stroke="#00623b"
        strokeWidth="3"
      />
      <Path d="M31 48 V109 M169 48 V109" stroke="#00623b" strokeWidth="3" />
      <Path
        d="M1 109 Q31 153 61 109Z M139 109 Q169 153 199 109Z"
        fill="url(#justice-green)"
      />
      {!pale && (
        <Path d="M0 179 Q99 133 200 179 Q100 153 0 179" fill="#ff8b08" />
      )}
    </Svg>
  );
}
export function LoadingScreen({
  locale = "ur",
  onComplete,
}: {
  locale?: Locale;
  onComplete?: () => void;
}) {
  const { width, height } = useWindowDimensions();
  const w = Math.min(width, 520),
    h = Math.max(580, height),
    s = w / 390;
  const rotation = useRef(new Animated.Value(0)).current;
  const [reduceMotion, setReduceMotion] = useState(true);
  useEffect(() => {
    AccessibilityInfo.isReduceMotionEnabled()
      .then(setReduceMotion)
      .catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener(
      "reduceMotionChanged",
      setReduceMotion,
    );
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (reduceMotion) return;
    const animation = Animated.loop(
      Animated.timing(rotation, {
        toValue: 1,
        duration: 1300,
        easing: Easing.linear,
        useNativeDriver: Platform.OS !== "web",
      }),
    );
    animation.start();
    return () => animation.stop();
  }, [reduceMotion, rotation]);
  useEffect(() => {
    if (!onComplete) return;
    const timer = setTimeout(onComplete, 2200);
    return () => clearTimeout(timer);
  }, [onComplete]);
  return (
    <View
      testID="loading-screen"
      accessibilityLabel={translate("HaqMera is loading", locale)}
      accessibilityLanguage={localeTag(locale)}
      style={l.root}
    >
      <View
        style={{
          width: w,
          height: h,
          overflow: "hidden",
          backgroundColor: "#fffcf8",
        }}
      >
        <Svg
          style={StyleSheet.absoluteFill}
          width={w}
          height={h}
          viewBox="0 0 390 844"
          preserveAspectRatio="none"
        >
          <Defs>
            <LinearGradient id="peach" x2="1" y2="1">
              <Stop stopColor="#ffe0d4" />
              <Stop offset="1" stopColor="#fff9ed" />
            </LinearGradient>
            <LinearGradient id="foot" x2="1">
              <Stop stopColor="#005235" />
              <Stop offset="1" stopColor="#008151" />
            </LinearGradient>
          </Defs>
          <Path d="M0 0 H228 Q180 65 106 61 Q36 67 0 112Z" fill="url(#peach)" />
          <Path
            d="M0 0 H134 Q130 40 83 60 Q25 78 0 110Z"
            fill="#ffe4da"
            opacity=".65"
          />
          <Path
            d="M390 263 Q357 321 330 342 Q304 374 390 452Z"
            fill="#fff4e4"
            opacity=".5"
          />
          <Path
            d="M0 459 Q70 494 95 533 Q174 600 283 528 Q343 471 390 469 V670 Q297 736 229 697 Q100 628 0 664Z"
            fill="#edf3e6"
            opacity=".65"
          />
          <Path
            d="M0 770 Q74 748 147 782 Q236 817 306 762 Q354 724 390 723 V844 H0Z"
            fill="#ff961c"
          />
          <Path
            d="M0 769 Q73 751 142 781 Q235 824 315 778 Q357 758 390 761 V844 H0Z"
            fill="url(#foot)"
          />
          <Path
            d="M0 805 Q70 783 155 813 Q217 838 311 844 H0Z"
            fill="#048454"
            opacity=".52"
          />
        </Svg>
        <View
          style={{
            position: "absolute",
            top: h * 0.18,
            left: w * 0.29,
            width: w * 0.42,
            height: w * 0.38,
          }}
        >
          <JusticeMark locale={locale} />
        </View>
        <View
          style={{
            position: "absolute",
            top: h * 0.35,
            width: w,
            alignItems: "center",
          }}
        >
          <Text
            style={{
              fontFamily: "sans-serif",
              fontWeight: "800",
              fontSize: 57 * s,
              letterSpacing: -2 * s,
              color: "#00633e",
            }}
          >
            {locale === "en" ? <>Haq<Text style={{ color: "#ff8707" }}>Mera</Text></> : "حق میرا"}
          </Text>
          <Text
            style={{
              color: "#303d42",
              fontSize: 20 * s,
              marginTop: 8 * s,
              textAlign: "center",
            }}
          >
            {translate("Your rights, our support", locale)}
          </Text>
        </View>
        <View
          pointerEvents="none"
          style={{
            position: "absolute",
            opacity: 0.12,
            top: h * 0.5,
            left: w * 0.26,
            width: w * 0.48,
            height: w * 0.44,
          }}
        >
          <JusticeMark pale locale={locale} />
        </View>
        <Svg
          pointerEvents="none"
          width={w}
          height={h * 0.21}
          viewBox="0 0 390 175"
          style={{ position: "absolute", top: h * 0.58, opacity: 0.22 }}
        >
          <Path
            d="M7 151 V88 H15 V101 H20 V68 H31 V152 M2 47 H77 L38 31Z M38 31 V150 M7 47 V70 M70 47 V72 M326 153 V83 H342 V63 H353 V100 H361 V46 H367 V154 M317 28 H385 M361 18 V153"
            fill="#91bc9c"
            stroke="#7cad88"
            strokeWidth="1.5"
          />
          <Path
            d="M36 173 Q35 123 57 117 L70 110 L94 111 L111 125 Q119 145 121 173Z M58 111 V95 Q49 77 56 62 Q67 47 82 57 Q98 64 96 84 L90 100 V116Z M49 69 Q48 47 72 45 Q95 46 98 69Z"
            fill="#62a182"
          />
          <Path
            d="M112 175 Q117 128 137 123 L148 119 L171 119 Q190 128 196 175Z M143 120 V108 Q135 95 139 81 Q147 69 159 72 Q178 76 177 94 L171 110 V124Z M134 85 Q130 66 154 63 Q177 64 179 83Z"
            fill="#6da889"
          />
          <Path
            d="M191 175 Q188 137 209 129 L221 122 H244 Q270 130 269 175Z M218 126 V112 Q211 105 212 89 Q214 73 230 74 Q249 76 250 94 Q250 110 241 116 V129Z"
            fill="#69a384"
          />
          <Path
            d="M259 175 Q269 138 270 109 Q266 84 275 67 Q284 48 302 54 Q327 58 328 90 Q328 111 335 129 Q345 151 346 175Z"
            fill="#78ad8f"
          />
          <Path
            d="M289 73 Q310 65 319 83 L315 108 Q307 124 293 114 Q285 102 289 73Z"
            fill="#b5d0b7"
          />
        </Svg>
        <View
          accessibilityRole="progressbar"
          accessibilityLabel={translate("Loading…", locale)}
          style={{
            position: "absolute",
            top: h * 0.79,
            width: w,
            alignItems: "center",
          }}
        >
          <Animated.View
            style={{
              width: 49 * s,
              height: 49 * s,
              transform: [
                {
                  rotate: rotation.interpolate({
                    inputRange: [0, 1],
                    outputRange: ["0deg", "360deg"],
                  }),
                },
              ],
            }}
          >
            <Svg width="100%" height="100%" viewBox="0 0 52 52">
              <Circle
                cx="26"
                cy="26"
                r="22"
                stroke="#e1e7e2"
                strokeWidth="6"
                fill="none"
              />
              <Path
                d="M6 17 A22 22 0 1 1 37 45"
                stroke="#006644"
                strokeWidth="6"
                strokeLinecap="round"
                fill="none"
              />
            </Svg>
          </Animated.View>
          <Text
            accessibilityLiveRegion="polite"
            style={{
              marginTop: 13 * s,
              color: "#303d42",
              fontSize: 17 * s,
              fontWeight: "600",
            }}
          >
            {translate("Loading…", locale)}
          </Text>
        </View>
      </View>
    </View>
  );
}
const l = StyleSheet.create({
  root: { flex: 1, alignItems: "center", backgroundColor: "#fffcf8" },
});
