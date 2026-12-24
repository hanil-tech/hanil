package com.hanilsteel.portal;

// ════════════════════════════════════════════════════════════════════
//   🔐 지문 · 얼굴 · 화면 잠금(PIN·패턴)으로 로그인
// ════════════════════════════════════════════════════════════════════
//   사용자 「로그인 시 지문 인식이나 핸드폰 로그인을 그대로 쓸 수 없나?」(2026-12-21)
//   ⭐ 한 번 비밀번호로 로그인하면 아이디·비밀번호를 **폰의 보안 칩(Android Keystore) 열쇠로 잠가** 둔다.
//      다음부터는 폰 잠금을 푸는 방법(지문·얼굴·PIN·패턴) 한 번이면 앱이 대신 로그인한다.
//   ⚠ 포털은 아무것도 안 바뀐다 — 앱이 같은 /login 을 부를 뿐이다(2단계 확인도 그대로 묻는다).
//   ⚠ 비밀번호가 바뀌어 로그인이 거절되면 저장한 것을 지우고 비밀번호를 다시 받는다.
//   ⚠ 폰에 화면 잠금이 아예 없으면 이 기능은 안 보인다(아무나 열 수 있는 폰에 비밀번호를 맡기지 않는다).

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.FragmentActivity;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class BioLogin {

    static final String ALIAS = "hanil_bio_login";
    static final String PREF = "hanilBio";
    static final int AUTH = BiometricManager.Authenticators.BIOMETRIC_WEAK | BiometricManager.Authenticators.DEVICE_CREDENTIAL;

    private BioLogin() {}

    interface Got {
        void ok(String id, String pw);
    }

    static SharedPreferences sp(Context c) {
        return c.getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    /** 이 폰에 화면 잠금(지문·얼굴·PIN·패턴)이 있나 */
    static boolean can(Context c) {
        try {
            return BiometricManager.from(c).canAuthenticate(AUTH) == BiometricManager.BIOMETRIC_SUCCESS;
        } catch (Exception e) {
            return false;
        }
    }

    static boolean on(Context c) {
        return sp(c).contains("blob") && can(c);
    }

    static String savedId(Context c) {
        return sp(c).getString("id", "");
    }

    static void off(Context c) {
        sp(c).edit().clear().apply();
        try {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            ks.deleteEntry(ALIAS);
        } catch (Exception ignore) {
        }
    }

    static SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(ALIAS)) return (SecretKey) ks.getKey(ALIAS, null);
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        g.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
        return g.generateKey();
    }

    /** 비밀번호 로그인이 된 뒤 — 아이디·비밀번호를 잠가 둔다 */
    static boolean save(Context c, String id, String pw) {
        try {
            Cipher ci = Cipher.getInstance("AES/GCM/NoPadding");
            ci.init(Cipher.ENCRYPT_MODE, key());
            byte[] enc = ci.doFinal((id + "\n" + pw).getBytes(StandardCharsets.UTF_8));
            sp(c).edit()
                    .putString("id", id)
                    .putString("iv", Base64.encodeToString(ci.getIV(), Base64.NO_WRAP))
                    .putString("blob", Base64.encodeToString(enc, Base64.NO_WRAP))
                    .apply();
            return true;
        } catch (Exception e) {
            off(c);
            return false;
        }
    }

    static String[] load(Context c) throws Exception {
        SharedPreferences s = sp(c);
        byte[] iv = Base64.decode(s.getString("iv", ""), Base64.NO_WRAP);
        byte[] blob = Base64.decode(s.getString("blob", ""), Base64.NO_WRAP);
        Cipher ci = Cipher.getInstance("AES/GCM/NoPadding");
        ci.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, iv));
        String t = new String(ci.doFinal(blob), StandardCharsets.UTF_8);
        int k = t.indexOf('\n');
        if (k <= 0) throw new Exception("저장된 로그인 정보가 깨졌습니다");
        return new String[]{t.substring(0, k), t.substring(k + 1)};
    }

    /** 지문·얼굴·PIN 을 묻고, 맞으면 아이디·비밀번호를 돌려준다 */
    static void ask(FragmentActivity a, Got got, BaseActivity.Done<String> fail) {
        BiometricPrompt.PromptInfo info = new BiometricPrompt.PromptInfo.Builder()
                .setTitle("한일특장 포털 로그인")
                .setSubtitle(savedId(a) + " 로 로그인")
                .setDescription("지문 · 얼굴 · 화면 잠금(PIN·패턴)으로 확인합니다")
                .setAllowedAuthenticators(AUTH)
                .build();
        BiometricPrompt p = new BiometricPrompt(a, ContextCompat.getMainExecutor(a), new BiometricPrompt.AuthenticationCallback() {
            @Override
            public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) {
                try {
                    String[] x = load(a);
                    got.ok(x[0], x[1]);
                } catch (Exception e) {
                    off(a);
                    fail.ok("저장된 로그인 정보를 읽지 못했습니다 — 비밀번호로 한 번 로그인해 주세요.");
                }
            }

            @Override
            public void onAuthenticationError(int code, CharSequence msg) {
                //  취소(뒤로·바깥 누름)는 조용히 — 비밀번호 칸이 그대로 있다
                if (code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_CANCELED
                        || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON) fail.ok("");
                else fail.ok(String.valueOf(msg));
            }
        });
        p.authenticate(info);
    }

    /** 저장하기 전에 이 폰 주인인지 확인(지문·얼굴·PIN) */
    static void confirm(FragmentActivity a, String title, Runnable ok) {
        BiometricPrompt.PromptInfo info = new BiometricPrompt.PromptInfo.Builder()
                .setTitle(title)
                .setDescription("지문 · 얼굴 · 화면 잠금으로 확인해 주세요")
                .setAllowedAuthenticators(AUTH)
                .build();
        new BiometricPrompt(a, ContextCompat.getMainExecutor(a), new BiometricPrompt.AuthenticationCallback() {
            @Override
            public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) {
                ok.run();
            }

            @Override
            public void onAuthenticationError(int code, CharSequence msg) {
                if (code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_CANCELED
                        || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON) return;
                android.widget.Toast.makeText(a, "지문 확인이 안 됐습니다: " + msg + " (" + code + ")", android.widget.Toast.LENGTH_LONG).show();
            }
        }).authenticate(info);
    }
}
