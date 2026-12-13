IF OBJECT_ID('tlc_preview.DimZone') IS NULL
BEGIN
 CREATE TABLE tlc_preview.DimZone(ZoneKey int PRIMARY KEY, Borough nvarchar(80), Zone nvarchar(160), ServiceArea nvarchar(80));
 ALTER TABLE tlc_preview.FactTrip ADD PickupZoneKey int REFERENCES tlc_preview.DimZone,
    DropoffZoneKey int REFERENCES tlc_preview.DimZone, Passengers int, Tolls decimal(14,2);
END
GO
IF OBJECT_ID('tlc_preview.DimTime') IS NULL
BEGIN
 CREATE TABLE tlc_preview.DimTime(HourKey int PRIMARY KEY, HourLabel char(5), Daypart varchar(20));
 DECLARE @h int=0;
 WHILE @h<24
 BEGIN
  INSERT tlc_preview.DimTime VALUES(@h, RIGHT('0'+CAST(@h AS varchar(2)),2)+':00',
   CASE WHEN @h<6 THEN '01 Overnight' WHEN @h<12 THEN '02 Morning' WHEN @h<18 THEN '03 Afternoon' ELSE '04 Evening' END);
  SET @h+=1;
 END;
END
GO
IF OBJECT_ID('tlc_preview.DimDate') IS NULL
BEGIN
 CREATE TABLE tlc_preview.DimDate(DateKey int PRIMARY KEY, CalendarDate date UNIQUE, PickupDay char(10), WeekdayName varchar(16), DayType varchar(10));
END
GO
CREATE OR ALTER VIEW tlc_preview.TripStar AS
SELECT BatchID, SourceRow, VendorKey, PaymentKey, PickupZoneKey, DropoffZoneKey,
 CAST(CONVERT(char(8),Pickup,112) AS int) PickupDateKey,
 CAST(CONVERT(char(8),Dropoff,112) AS int) DropoffDateKey,
 DATEPART(hour,Pickup) PickupHourKey, DATEPART(hour,Dropoff) DropoffHourKey,
 SecondsElapsed/60.0 MinutesElapsed, Miles, Fare, Total, Tip, Tolls, Passengers
FROM tlc_preview.FactTrip WHERE BatchID=(SELECT MAX(BatchID) FROM tlc_preview.Batch)
