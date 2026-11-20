using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using Quaver.API.Maps;
using Quaver.API.Maps.Parsers;
using Quaver.API.Maps.Processors.Rating;

if (args.Length != 2 || !double.TryParse(args[1], NumberStyles.Float,
        CultureInfo.InvariantCulture, out var accuracy) || !double.IsFinite(accuracy)
        || accuracy < 0 || accuracy > 100)
{
    Console.Error.WriteLine("Usage: QuaverCalculator <chart.osu|chart.qua> <accuracy-percent>");
    return 1;
}

var map = Path.GetExtension(args[0]) switch
{
    ".osu" => new OsuBeatmap(args[0]).ToQua(),
    ".qua" => Qua.Parse(args[0]),
    _ => throw new ArgumentException("Use an .osu or .qua chart.")
};
if (map.GetKeyCount() != 4 || map.HasScratchKey)
    throw new ArgumentException("Expected a 4K chart.");

map.Sort();
var difficulty = map.SolveDifficulty().OverallDifficulty;
var rating = new RatingProcessorKeys(difficulty).CalculateRating(accuracy);
var notes = map.HitObjects.Select(note => new int?[]
{
    checked((int)note.StartTime), note.Lane - 1, note.IsLongNote ? note.EndTime : null
});
Console.WriteLine(JsonSerializer.Serialize(new { difficulty, rating, notes }));
return 0;
