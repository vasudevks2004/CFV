package ai.naadan.mobile;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.io.IOException;
import java.util.concurrent.atomic.AtomicInteger;

/** Localized display is chosen from metadata; recovery/JVM messages remain unchanged. */
public final class UiErrorsTest {
    private static final class Messages implements UiErrors.Messages {
        int resource;
        int quantity = -1;
        Object[] arguments;

        public String get(int resource, Object... arguments) {
            this.resource = resource;
            this.arguments = arguments;
            return "localized-" + resource;
        }

        @Override
        public String quantity(int resource, int count, Object... arguments) {
            quantity = count;
            return get(resource, arguments);
        }
    }

    @Test
    public void invalidPairingRetainsLegacyMessageAndSuppliesResourceMetadata() {
        IOException error =
                assertThrows(
                        IOException.class,
                        () -> new PairingStore.Pairing("https://127.0.0.1:8765", null, "a".repeat(64)));
        assertEquals(
                "The connection code has an invalid credential. Copy a new code from your laptop.",
                error.getMessage());
        assertTrue(error instanceof UiErrors.LocalizedIOException);
        Messages messages = new Messages();
        assertEquals(
                "localized-" + ((UiErrors.LocalizedIOException) error).resourceId,
                UiErrors.message(messages, error));
        assertTrue(messages.resource != 0);
        assertEquals(0, messages.arguments.length);
    }

    @Test
    public void typedMetadataNeverInfersTranslationFromEnglishText() {
        Messages messages = new Messages();
        IOException typed = UiErrors.error(R.string.phone_error_unknown, "legacy fallback must not display");
        assertEquals("localized-" + R.string.phone_error_unknown, UiErrors.message(messages, typed));
        String untypedMessage = "The laptop certificate changed or expired.";
        assertEquals(untypedMessage, UiErrors.message(messages, new IOException(untypedMessage)));
    }

    @Test
    public void identityErrorKeepsItsTypeAndUsesCertificateRecoveryResource() {
        BridgeClient.IdentityException error = new BridgeClient.IdentityException();
        assertTrue(error instanceof IOException);
        assertTrue(error.getMessage().contains("Verify it came from your own laptop."));
        Messages messages = new Messages();
        UiErrors.message(messages, error);
        assertEquals(R.string.phone_error_identity_changed, messages.resource);
        assertEquals(0, messages.arguments.length);
    }

    @Test
    public void authenticationFailuresNeverDisplayAnUntrustedServerPayload() {
        String rejected = "untrusted server data";
        BridgeClient.ApiException error = new BridgeClient.ApiException(401, rejected);
        Messages messages = new Messages();
        assertFalse(UiErrors.message(messages, error).contains(rejected));
        assertEquals(R.string.phone_error_credential_changed, messages.resource);
        assertEquals(rejected, error.getMessage());
    }

    @Test
    public void rateLimitDisplayUsesOnlyABoundedNumericArgument() {
        Messages messages = new Messages();
        UiErrors.message(messages, new BridgeClient.ApiException(429, "untrusted", Integer.MAX_VALUE));
        assertEquals(R.plurals.phone_error_throttled, messages.resource);
        assertEquals(300, messages.quantity);
        assertArrayEquals(new Object[] {300}, messages.arguments);
        UiErrors.message(messages, new BridgeClient.ApiException(429, "untrusted", -20));
        assertArrayEquals(new Object[] {30}, messages.arguments);
        assertEquals(30, messages.quantity);
        UiErrors.message(messages, new BridgeClient.ApiException(429, "untrusted", 1));
        assertArrayEquals(new Object[] {1}, messages.arguments);
        assertEquals(1, messages.quantity);
    }

    @Test
    public void dynamicBackendTextIsReturnedAsPlainTextWithoutTranslationMatching() {
        String data = "<untrusted> backend text";
        AtomicInteger resolutions = new AtomicInteger();
        String result =
                UiErrors.message(
                        (resource, arguments) -> {
                            resolutions.incrementAndGet();
                            return "unexpected";
                        },
                        new BridgeClient.ApiException(409, data));
        assertEquals(data, result);
        assertEquals(0, resolutions.get());
    }

    @Test
    public void absentBackendMessageHasAnExplicitResourceInsteadOfEnglishMatching() {
        Messages messages = new Messages();
        BridgeClient.ApiException error =
                new BridgeClient.ApiException(
                        500,
                        "The laptop could not complete this request.",
                        0,
                        R.string.phone_error_request_failed);
        UiErrors.message(messages, error);
        assertEquals(R.string.phone_error_request_failed, messages.resource);
        assertEquals("The laptop could not complete this request.", error.getMessage());
    }

    @Test
    public void apiPayloadRedactionPrecedesTheExistingFiveHundredCharacterBound() {
        String credential = "a".repeat(43);
        assertEquals(
                "before [removed] after [removed]",
                BridgeClient.redactApiMessage("before " + credential + " after " + credential, credential));
        String clipped = BridgeClient.redactApiMessage(credential + "z".repeat(700) + credential, credential);
        assertEquals(500, clipped.length());
        assertTrue(clipped.startsWith("[removed]"));
        assertFalse(clipped.contains(credential));
    }

    @Test
    public void formattingArgumentsAreSnapshotsAndNeverMutableFromCallers() {
        Object[] arguments = {12};
        UiErrors.LocalizedIOException error =
                UiErrors.error(R.plurals.phone_error_throttled, "legacy", arguments);
        arguments[0] = 99;
        error.formatArguments()[0] = 300;
        assertArrayEquals(new Object[] {12}, error.formatArguments());
        assertEquals("legacy", error.getMessage());
    }

    @Test
    public void storageWrapperPreservesTypedMetadataAndDoesNotLeakUnexpectedErrorText() {
        IOException typed = UiErrors.error(R.string.phone_error_unknown, "existing fallback");
        assertSame(typed, UiErrors.ioFailure(typed, R.string.phone_error_unknown, "other fallback"));
        IOException wrapped =
                UiErrors.ioFailure(
                        new IllegalStateException("private data"),
                        R.string.phone_error_unknown,
                        "safe fallback");
        assertEquals("safe fallback", wrapped.getMessage());
        assertTrue(wrapped instanceof UiErrors.LocalizedIOException);
    }

    @Test
    public void errorsWithoutMessagesUseTheLocalizedGenericFallback() {
        Messages messages = new Messages();
        UiErrors.message(messages, new IOException());
        assertEquals(R.string.phone_error_unknown, messages.resource);
        UiErrors.message(messages, null);
        assertEquals(R.string.phone_error_unknown, messages.resource);
    }
}
