package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

import org.junit.Test;

import java.io.InputStream;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.CertificateExpiredException;
import java.security.cert.CertificateFactory;
import java.security.cert.CertificateNotYetValidException;
import java.security.cert.X509Certificate;
import java.util.Locale;

/** Actual public X.509 fixture certificates; no sockets, Android service or private key. */
public final class PinnedTrustManagerTest {
    private static X509Certificate certificate(String name) throws Exception {
        try (InputStream input =
                PinnedTrustManagerTest.class.getResourceAsStream("/certificates/" + name + ".der")) {
            if (input == null) throw new AssertionError("Public certificate fixture is missing");
            return (X509Certificate) CertificateFactory.getInstance("X.509").generateCertificate(input);
        }
    }

    private static String fingerprint(X509Certificate certificate) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded());
        StringBuilder value = new StringBuilder();
        for (byte item : digest) value.append(String.format(Locale.ROOT, "%02x", item & 255));
        return value.toString();
    }

    @Test
    public void exactValidSelfSignedLeafIsAccepted() throws Exception {
        X509Certificate leaf = certificate("valid");
        new PinnedTrustManager(fingerprint(leaf))
                .checkServerTrusted(new X509Certificate[] {leaf}, "ECDHE_ECDSA");
    }

    @Test
    public void matchingFingerprintIsCaseInsensitiveOnlyAtConstruction() throws Exception {
        X509Certificate leaf = certificate("valid");
        new PinnedTrustManager(fingerprint(leaf).toUpperCase(Locale.ROOT))
                .checkServerTrusted(new X509Certificate[] {leaf}, "ECDHE_ECDSA");
    }

    @Test
    public void anotherValidLeafCannotUseThePairedIdentity() throws Exception {
        X509Certificate paired = certificate("valid");
        X509Certificate other = certificate("other");
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(paired));
        assertThrows(
                CertificateException.class,
                () -> trust.checkServerTrusted(new X509Certificate[] {other}, "ECDHE_ECDSA"));
    }

    @Test
    public void expiredLeafIsRejectedEvenWithItsExactPin() throws Exception {
        X509Certificate expired = certificate("expired");
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(expired));
        assertThrows(
                CertificateExpiredException.class,
                () -> trust.checkServerTrusted(new X509Certificate[] {expired}, "ECDHE_ECDSA"));
    }

    @Test
    public void futureLeafIsRejectedEvenWithItsExactPin() throws Exception {
        X509Certificate future = certificate("future");
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(future));
        assertThrows(
                CertificateNotYetValidException.class,
                () -> trust.checkServerTrusted(new X509Certificate[] {future}, "ECDHE_ECDSA"));
    }

    @Test
    public void missingLeafCannotAuthenticate() throws Exception {
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(certificate("valid")));
        assertThrows(CertificateException.class, () -> trust.checkServerTrusted(null, "ECDHE_ECDSA"));
        assertThrows(
                CertificateException.class,
                () -> trust.checkServerTrusted(new X509Certificate[0], "ECDHE_ECDSA"));
        assertThrows(
                CertificateException.class,
                () -> trust.checkServerTrusted(new X509Certificate[] {null}, "ECDHE_ECDSA"));
    }

    @Test
    public void pairedCertificateLaterInAnUntrustedChainIsNotAFallback() throws Exception {
        X509Certificate paired = certificate("valid");
        X509Certificate other = certificate("other");
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(paired));
        assertThrows(
                CertificateException.class,
                () -> trust.checkServerTrusted(new X509Certificate[] {other, paired}, "ECDHE_ECDSA"));
    }

    @Test
    public void clientCertificatesAndInvalidPinsAreRejected() throws Exception {
        PinnedTrustManager trust = new PinnedTrustManager(fingerprint(certificate("valid")));
        assertThrows(CertificateException.class, () -> trust.checkClientTrusted(null, "RSA"));
        for (String pin : new String[] {null, "", "a".repeat(63), "g".repeat(64), "a".repeat(64) + "\n"}) {
            assertThrows(CertificateException.class, () -> new PinnedTrustManager(pin));
        }
        assertEquals(0, trust.getAcceptedIssuers().length);
    }
}
