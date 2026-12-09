package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.io.IOException;
import java.util.Random;
import java.util.concurrent.TimeUnit;
import org.junit.Test;

/** Recovery decisions run without sockets, a Keystore, or message fixtures. */
public final class BridgeRecoveryTest {
    @Test
    public void retryAfterIsBoundedAndMalformedValuesUseSafeDefault() {
        assertEquals(1, BridgeRecovery.retryAfterSeconds("0"));
        assertEquals(1, BridgeRecovery.retryAfterSeconds("1"));
        assertEquals(300, BridgeRecovery.retryAfterSeconds("300"));
        assertEquals(300, BridgeRecovery.retryAfterSeconds("9999999999"));
        for (String value : new String[]{null, "", "-1", "1.5", "+2", " 5", "5\r\n", "Wed, 21 Oct 2030 07:28:00 GMT", "9".repeat(10000)}) {
            assertEquals(30, BridgeRecovery.retryAfterSeconds(value));
        }
    }

    @Test
    public void arbitraryRetryHeadersCannotProduceUnboundedOrNegativeWaits() {
        Random random = new Random(0x5eeda11L);
        for (int sample = 0; sample < 4000; sample++) {
            StringBuilder header = new StringBuilder();
            int length = random.nextInt(100);
            for (int i = 0; i < length; i++) header.append((char) random.nextInt(0x10000));
            int wait = BridgeRecovery.retryAfterSeconds(header.toString());
            assertTrue(wait >= 1 && wait <= 300);
        }
    }

    @Test
    public void waitsUseMonotonicDeadlineAndRoundUpPartialSeconds() {
        long now = 1234567L;
        assertEquals(0, BridgeRecovery.remainingSeconds(0, now));
        assertEquals(0, BridgeRecovery.remainingSeconds(now, now));
        assertEquals(0, BridgeRecovery.remainingSeconds(now - 1, now));
        assertEquals(1, BridgeRecovery.remainingSeconds(now + 1, now));
        assertEquals(2, BridgeRecovery.remainingSeconds(now + TimeUnit.SECONDS.toNanos(1) + 1, now));
        assertEquals(300, BridgeRecovery.remainingSeconds(now + TimeUnit.HOURS.toNanos(1), now));
    }

    @Test
    public void authRateLimitAndUnconfirmedServerFailuresKeepRequestIdentity() {
        for (int status : new int[]{401, 408, 429, 500, 503}) assertTrue(BridgeRecovery.keepPendingRequest(status));
        for (int status : new int[]{400, 403, 404, 409, 413, 415}) assertFalse(BridgeRecovery.keepPendingRequest(status));
    }

    @Test
    public void replacementIsBlockedWhileAnyUnsentWorkRemains() {
        assertFalse(BridgeRecovery.blocksIdentityReplacement(" \n", false, 0, false));
        assertFalse(BridgeRecovery.blocksIdentityReplacement(null, false, 0, false));
        assertTrue(BridgeRecovery.blocksIdentityReplacement("draft", false, 0, false));
        assertTrue(BridgeRecovery.blocksIdentityReplacement("", true, 0, false));
        assertTrue(BridgeRecovery.blocksIdentityReplacement("", false, 1, false));
        assertTrue(BridgeRecovery.blocksIdentityReplacement("", false, 0, true));
    }

    @Test
    public void samePinCredentialRefreshCannotClassifyAnotherCertificateAsSameLaptop() throws IOException {
        PairingStore.Pairing previous = new PairingStore.Pairing("https://192.168.1.20:8765", "a".repeat(43), "ab".repeat(32));
        PairingStore.Pairing refreshed = new PairingStore.Pairing("https://192.168.1.21:8765", "b".repeat(43), "AB".repeat(32));
        PairingStore.Pairing changed = new PairingStore.Pairing(previous.url, previous.token, "cd".repeat(32));
        assertTrue(previous.sameIdentity(refreshed));
        assertFalse(previous.sameIdentity(changed));
        assertFalse(previous.sameIdentity(null));
    }

    @Test
    public void recoveryMessagesDescribeCredentialAndCertificateRefreshSeparately() {
        assertTrue(BridgeRecovery.CREDENTIAL_CHANGED.contains("credential"));
        assertTrue(BridgeRecovery.CREDENTIAL_CHANGED.contains("drafts and outbox"));
        assertTrue(new BridgeClient.IdentityException().getMessage().contains("certificate"));
        assertTrue(new BridgeClient.IdentityException().getMessage().contains("own laptop"));
        BridgeClient.ApiException rateLimit = new BridgeClient.ApiException(429, "Wait before trying again.", 300);
        assertEquals(429, rateLimit.status);
        assertEquals(300, rateLimit.retryAfterSeconds);
    }
}
