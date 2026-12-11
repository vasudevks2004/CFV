package ai.naadan.mobile;

import android.annotation.SuppressLint;

import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;

import javax.net.ssl.X509TrustManager;

/** Trust exactly the user-paired leaf, with validity checks before any credential is sent. */
@SuppressLint("CustomX509TrustManager")
final class PinnedTrustManager implements X509TrustManager {
    private final byte[] expected;

    PinnedTrustManager(String fingerprint) throws CertificateException {
        if (fingerprint == null || !fingerprint.matches("[a-fA-F0-9]{64}")) {
            throw new CertificateException("The paired laptop identity is invalid.");
        }
        expected = new byte[32];
        for (int i = 0; i < expected.length; i++) {
            expected[i] = (byte) Integer.parseInt(fingerprint.substring(i * 2, i * 2 + 2), 16);
        }
    }

    @Override
    public X509Certificate[] getAcceptedIssuers() {
        return new X509Certificate[0];
    }

    @Override
    public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException {
        throw new CertificateException("Client certificates are not used.");
    }

    @Override
    public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
        if (chain == null || chain.length == 0 || chain[0] == null) {
            throw new CertificateException("Missing laptop certificate.");
        }
        try {
            chain[0].checkValidity();
            byte[] actual = MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded());
            if (!MessageDigest.isEqual(actual, expected)) {
                throw new CertificateException("Laptop identity changed.");
            }
        } catch (CertificateException error) {
            throw error;
        } catch (GeneralSecurityException | RuntimeException error) {
            throw new CertificateException("The laptop identity could not be verified.");
        }
    }
}
