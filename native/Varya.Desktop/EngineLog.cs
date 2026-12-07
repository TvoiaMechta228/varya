using System.Text;

namespace Varya_Desktop;

/// <summary>Ограничивать журнал всего сеанса, сохраняя один предыдущий файл.</summary>
internal sealed class EngineLog(string path, long maxBytes = 1000000) : IDisposable
{
    private StreamWriter? writer;
    public void WriteLine(string line)
    {
        line = line.Length > 16000 ? line[..16000] + " [обрезано]" : line;
        var size = Encoding.UTF8.GetByteCount(line + Environment.NewLine);
        if (writer != null && writer.BaseStream.Length + size > maxBytes)
        {
            writer.Dispose();
            writer = null;
        }
        if (writer is null)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path))!);
            if (File.Exists(path) && new FileInfo(path).Length + size > maxBytes)
                File.Move(path, path + ".old", true);
            writer = new StreamWriter(path, true, new UTF8Encoding(false)) { AutoFlush = true };
        }
        writer.WriteLine(line);
    }
    public void Dispose() => writer?.Dispose();
}
