using System.Text.Json;

namespace Varya_Desktop;

/// <summary>Проверять конверт сообщения до передачи в интерфейс.</summary>
internal static class EngineMessage
{
    public static bool TryParse(string line, out string kind, out JsonElement value)
    {
        kind = "";
        value = default;
        if (line.Length > 200000) return false;
        try
        {
            using var document = JsonDocument.Parse(line);
            var root = document.RootElement;
            if (root.ValueKind != JsonValueKind.Object
                || !root.TryGetProperty("kind", out var name)
                || name.ValueKind != JsonValueKind.String
                || string.IsNullOrWhiteSpace(name.GetString())
                || !root.TryGetProperty("value", out var content)) return false;
            kind = name.GetString()!;
            value = content.Clone();
            return true;
        }
        catch (JsonException) { return false; }
    }
}
