using NUnit.Framework;
using SeedeXR.Kionjo.EditorTools;
using UnityEngine;

namespace SeedeXR.Kionjo.Tests
{
    public class TimelineSidecarTests
    {
        static CutPlan Plan()
        {
            var p = new CutPlan { Width = 1280, Height = 720, Fps = 30, BaseName = "Trailer" };
            p.Segments.Add(new CutSegment { Label = "01_C01", Kind = SegmentKind.Black, Duration = 7.5f, FilmStart = 0f, ShotId = "card-1" });
            p.Segments.Add(new CutSegment { Label = "02_S01", Kind = SegmentKind.Video, SourcePath = "D:/T/S03_take06.mp4", SourceIn = 0.5f,
                                            Duration = 6f, FilmStart = 7.5f, ShotId = "shot-1" });
            return p;
        }

        [Test]
        public void From_ListsSegmentsInFilmOrder_WithShotIds()
        {
            var s = TimelineSidecar.From(Plan(), "draft01", "D:/cut/draft01");
            Assert.AreEqual("draft01", s.draft);
            Assert.AreEqual("Trailer", s.baseName);
            Assert.AreEqual(30, s.fps);
            Assert.AreEqual(13.5f, s.totalSeconds, 1e-4);
            Assert.AreEqual(2, s.segments.Count);
            Assert.AreEqual("01_C01", s.segments[0].label);
            Assert.AreEqual("Black", s.segments[0].kind);
            Assert.AreEqual("02_S01", s.segments[1].label);
            Assert.AreEqual("Video", s.segments[1].kind);
            Assert.AreEqual("shot-1", s.segments[1].shotId);
            Assert.AreEqual("D:/T/S03_take06.mp4", s.segments[1].source);
            Assert.AreEqual(0.5f, s.segments[1].sourceIn, 1e-4);
            Assert.AreEqual(6f, s.segments[1].duration, 1e-4);
            Assert.AreEqual(7.5f, s.segments[1].filmStart, 1e-4);
        }

        [Test]
        public void Card_Source_IsSegFile()
        {
            var s = TimelineSidecar.From(Plan(), "draft01", "D:/cut/draft01");
            StringAssert.EndsWith("D:/cut/draft01/seg/01_C01.mp4", s.segments[0].source.Replace('\\', '/'));
            Assert.AreEqual(0f, s.segments[0].sourceIn);
        }

        [Test]
        public void Json_RoundTrips()
        {
            var json = TimelineSidecar.From(Plan(), "draft01", "D:/cut/draft01").ToJson();
            var back = JsonUtility.FromJson<TimelineSidecar>(json);
            Assert.AreEqual("02_S01", back.segments[1].label);
            Assert.AreEqual(7.5f, back.segments[1].filmStart, 1e-4);
            Assert.AreEqual("draft01", back.draft);
        }
    }
}
