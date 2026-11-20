using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using Quaver.API.Helpers;
using Quaver.API.Maps;
using Quaver.API.Maps.Parsers;
using Quaver.API.Maps.Processors.Rating;

if (args.Length is < 2 or > 3 || !double.TryParse(args[1], NumberStyles.Float,
        CultureInfo.InvariantCulture, out var accuracy) || !double.IsFinite(accuracy)
        || accuracy < 0 || accuracy > 100)
{
    Console.Error.WriteLine("Usage: QuaverCalculator <chart.osu|chart.qua> <accuracy-percent> [rate]");
    return 1;
}

var map = Path.GetExtension(args[0]) switch
{
    ".osu" => new OsuBeatmap(args[0]).ToQua(),
    ".qua" => Qua.Parse(args[0]),
    _ => throw new ArgumentException("Use an .osu or .qua chart.")
};
if (map.GetKeyCount() is not (4 or 7) || map.HasScratchKey)
    throw new ArgumentException("Expected a 4K or 7K chart.");

var rate = args.Length == 3 ? float.Parse(args[2], CultureInfo.InvariantCulture) : 1f;
var mods = ModHelper.GetModsFromRate(rate);
if (!float.IsFinite(rate) || Math.Abs(ModHelper.GetRateFromMods(mods) - rate) > 0.0001f)
    throw new ArgumentException("Quaver does not support this playback rate.");

map.Sort();
var difficulty = map.SolveDifficulty(mods).OverallDifficulty;
var rating = new RatingProcessorKeys(difficulty).CalculateRating(accuracy);
var notes = map.HitObjects.Where(note => note.Type != Quaver.API.Enums.HitObjectType.Mine).Select(note => new double?[]
{
    note.StartTime, note.Lane - 1, note.IsLongNote ? note.EndTime : null
});
Console.WriteLine(JsonSerializer.Serialize(new { difficulty, rating, notes, keys = map.GetKeyCount() }));
return 0;
