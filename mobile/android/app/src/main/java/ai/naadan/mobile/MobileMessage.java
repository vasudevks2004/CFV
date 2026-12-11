package ai.naadan.mobile;

final class MobileMessage {
    final String role;
    String text;

    MobileMessage(String role, String text) {
        this.role = role;
        this.text = text;
    }
}
