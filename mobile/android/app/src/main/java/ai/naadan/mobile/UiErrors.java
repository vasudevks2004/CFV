package ai.naadan.mobile;

import android.content.Context;

import java.io.IOException;

/** Resource-based display metadata; legacy exception messages remain stable for recovery callers. */
final class UiErrors {
    interface Messages {
        String get(int resourceId, Object... arguments);

        default String quantity(int resourceId, int count, Object... arguments) {
            return get(resourceId, arguments);
        }
    }

    static class LocalizedIOException extends IOException {
        final int resourceId;
        private final Object[] arguments;

        LocalizedIOException(int resourceId, String fallback, Object... arguments) {
            super(fallback);
            this.resourceId = resourceId;
            this.arguments = arguments.clone();
        }

        Object[] formatArguments() {
            return arguments.clone();
        }
    }

    static LocalizedIOException error(int resourceId, String fallback, Object... arguments) {
        return new LocalizedIOException(resourceId, fallback, arguments);
    }

    static IOException ioFailure(Throwable error, int resourceId, String fallback) {
        return error instanceof IOException ? (IOException) error : error(resourceId, fallback);
    }

    static String message(Context context, Throwable error) {
        return message(
                new Messages() {
                    @Override
                    public String get(int resourceId, Object... arguments) {
                        return arguments.length == 0
                                ? context.getString(resourceId)
                                : context.getString(resourceId, arguments);
                    }

                    @Override
                    public String quantity(int resourceId, int count, Object... arguments) {
                        return arguments.length == 0
                                ? context.getResources().getQuantityString(resourceId, count)
                                : context.getResources().getQuantityString(resourceId, count, arguments);
                    }
                },
                error);
    }

    // The resolver seam tests localization decisions without Android framework services.
    static String message(Messages messages, Throwable error) {
        if (error instanceof LocalizedIOException) {
            LocalizedIOException localized = (LocalizedIOException) error;
            return messages.get(localized.resourceId, localized.formatArguments());
        }
        if (error instanceof BridgeClient.ApiException) {
            BridgeClient.ApiException api = (BridgeClient.ApiException) error;
            if (api.status == 401) return messages.get(R.string.phone_error_credential_changed);
            if (api.status == 429) {
                int seconds = api.retryAfterSeconds > 0 ? Math.min(300, api.retryAfterSeconds) : 30;
                return messages.quantity(R.plurals.phone_error_throttled, seconds, seconds);
            }
            if (api.messageResource != 0) return messages.get(api.messageResource);
        }
        // Backend/OS text is still untrusted plain text. Do not infer a translation from English.
        String message = error == null ? null : error.getMessage();
        return message == null ? messages.get(R.string.phone_error_unknown) : message;
    }

    private UiErrors() {}
}
