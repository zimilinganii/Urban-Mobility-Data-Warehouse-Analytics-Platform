IF SCHEMA_ID('tlc_preview') IS NULL EXEC('CREATE SCHEMA tlc_preview')
GO
IF OBJECT_ID('tlc_preview.Batch') IS NULL
BEGIN
 CREATE TABLE tlc_preview.Batch (
   BatchID int IDENTITY PRIMARY KEY, SourceFile nvarchar(240), RowsRead int,
   LoadedUtc datetime2 DEFAULT SYSUTCDATETIME());
 CREATE TABLE tlc_preview.DimVendor (VendorKey int IDENTITY PRIMARY KEY, Vendor varchar(40) UNIQUE NOT NULL);
 CREATE TABLE tlc_preview.DimPayment (PaymentKey int IDENTITY PRIMARY KEY, Payment varchar(40) UNIQUE NOT NULL);
 CREATE TABLE tlc_preview.FactTrip (
   BatchID int REFERENCES tlc_preview.Batch, SourceRow int,
   VendorKey int NOT NULL REFERENCES tlc_preview.DimVendor,
   PaymentKey int NOT NULL REFERENCES tlc_preview.DimPayment,
   Pickup datetime2 NOT NULL, Dropoff datetime2 NOT NULL, SecondsElapsed int NOT NULL,
   Miles decimal(14,4), Fare decimal(14,2), Tip decimal(14,2), Total decimal(14,2),
   PRIMARY KEY(BatchID,SourceRow));
 CREATE TABLE tlc_preview.Rejected (
   BatchID int REFERENCES tlc_preview.Batch, SourceRow int, Reason varchar(80),
   PRIMARY KEY(BatchID,SourceRow));
END
GO
CREATE OR ALTER VIEW tlc_preview.Trips AS
SELECT f.BatchID,f.SourceRow, v.Vendor,p.Payment,
 CONVERT(date,Pickup) PickupDate, DATEPART(hour,Pickup) PickupHour,
 CONVERT(char(10),Pickup,23) PickupDay, RIGHT('0'+CONVERT(varchar(2),DATEPART(hour,Pickup)),2)+':00' HourLabel,
 SecondsElapsed/60.0 MinutesElapsed,Miles,Fare,Tip,Total
FROM tlc_preview.FactTrip f
JOIN tlc_preview.DimVendor v ON v.VendorKey=f.VendorKey
JOIN tlc_preview.DimPayment p ON p.PaymentKey=f.PaymentKey
WHERE f.BatchID=(SELECT MAX(BatchID) FROM tlc_preview.Batch)
GO
CREATE OR ALTER VIEW tlc_preview.Quality AS
SELECT Reason,COUNT_BIG(*) AS Records FROM tlc_preview.Rejected
WHERE BatchID=(SELECT MAX(BatchID) FROM tlc_preview.Batch)
GROUP BY Reason
UNION ALL SELECT 'Accepted',COUNT_BIG(*) FROM tlc_preview.Trips
