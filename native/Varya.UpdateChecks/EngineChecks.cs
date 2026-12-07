using Varya_Desktop;

static class EngineChecks
{
    public static void Run()
    {
        foreach (var invalid in new[] {"{", "[]", "null", "{}", "{\"kind\":1,\"value\":0}", "{\"kind\":\"ready\"}", new string('x', 200001)})
            if (EngineMessage.TryParse(invalid, out _, out _)) throw new Exception("Некорректное сообщение принято");
        if (!EngineMessage.TryParse("{\"kind\":\"assistant\",\"value\":\"Привет\"}", out var kind, out var value)
            || kind != "assistant" || value.GetString() != "Привет") throw new Exception("Сообщение потеряно после разбора");
        var folder = Path.Combine(Path.GetTempPath(), "varya-engine-check-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try
        {
            var path = Path.Combine(folder, "engine.log");
            using (var log = new EngineLog(path, 256))
                for (var i = 0; i < 50; i++) log.WriteLine($"{i}: диагностическое сообщение");
            if (Directory.GetFiles(folder).Length != 2 || new FileInfo(path).Length > 256 || new FileInfo(path + ".old").Length > 256)
                throw new Exception("Журнал не ограничен в течение сеанса");
            if (!File.ReadAllText(path).Contains("49:")) throw new Exception("Последнее сообщение потеряно");
        }
        finally { Directory.Delete(folder, true); }
        Console.WriteLine("Проверки протокола и ротации журнала прошли.");
    }
}
