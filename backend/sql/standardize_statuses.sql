-- ============================================================================
-- 표준ize (Unify) Arabic status spellings across the production geoportal DB
-- Run once on production after deploying code that normalizes incoming values.
-- Safe to re-run: only updates rows whose value differs from the canonical spelling.
-- Column names are case-sensitive in this DB (quoted), hence the double quotes.
-- ============================================================================

BEGIN;

-- Survey status: whole-word variants that the loose fold cannot catch
UPDATE public.requests
   SET "Survey_Status" = 'تم المعاينه'
 WHERE "Survey_Status" = 'تمت المعاينة';

UPDATE public.requests
   SET "Survey_Status" = 'تم المعاينه'
 WHERE "Survey_Status" = 'تم المعاينة';

UPDATE public.requests
   SET "Survey_Status" = 'لم يتم المعاينه'
 WHERE "Survey_Status" = 'لم تتم المعاينة';

UPDATE public.requests
   SET "Survey_Status" = 'اعاده معاينه'
 WHERE "Survey_Status" = 'إعادة المعاينة';

UPDATE public.mudryia_requests
   SET "Survey_Status" = 'تم المعاينه'
 WHERE "Survey_Status" = 'تمت المعاينة';

UPDATE public.mudryia_requests
   SET "Survey_Status" = 'لم يتم المعاينه'
 WHERE "Survey_Status" = 'لم تتم المعاينة';

UPDATE public.mudryia_requests
   SET "Survey_Status" = 'اعاده معاينه'
 WHERE "Survey_Status" = 'إعادة المعاينة';

-- Request status: whole-word variants that the loose fold cannot catch
UPDATE public.requests
   SET "Request_Status" = 'تم الارسال'
 WHERE "Request_Status" = 'تم الإرسال';

UPDATE public.requests
   SET "Request_Status" = 'لم يتم الارسال'
 WHERE "Request_Status" = 'لم يتم الإرسال';

UPDATE public.requests
   SET "Request_Status" = 'تم الرفع ع المنظومة'
 WHERE "Request_Status" = 'تم الرفع على المنظومة';

UPDATE public.requests
   SET "Request_Status" = 'لم يتم الرفع ع المنظومة'
 WHERE "Request_Status" = 'لم يتم الرفع على المنظومة';

UPDATE public.mudryia_requests
   SET "Request_Status" = 'تم الارسال'
 WHERE "Request_Status" = 'تم الإرسال';

UPDATE public.mudryia_requests
   SET "Request_Status" = 'لم يتم الارسال'
 WHERE "Request_Status" = 'لم يتم الإرسال';

UPDATE public.mudryia_requests
   SET "Request_Status" = 'تم الرفع ع المنظومة'
 WHERE "Request_Status" = 'تم الرفع على المنظومة';

UPDATE public.mudryia_requests
   SET "Request_Status" = 'لم يتم الرفع ع المنظومة'
 WHERE "Request_Status" = 'لم يتم الرفع على المنظومة';

-- Report how many rows were unified
SELECT 'requests' AS tbl, "Survey_Status" AS status, count(*) AS rows_unified
FROM public.requests
WHERE "Survey_Status" IN ('تم المعاينه','لم يتم المعاينه','اعاده معاينه')
GROUP BY "Survey_Status"
UNION ALL
SELECT 'requests', "Request_Status", count(*)
FROM public.requests
WHERE "Request_Status" IN ('تم الارسال','لم يتم الارسال','تم الرفع ع المنظومة','لم يتم الرفع ع المنظومة')
GROUP BY "Request_Status"
UNION ALL
SELECT 'mudryia_requests', "Survey_Status", count(*)
FROM public.mudryia_requests
WHERE "Survey_Status" IN ('تم المعاينه','لم يتم المعاينه','اعاده معاينه')
GROUP BY "Survey_Status"
UNION ALL
SELECT 'mudryia_requests', "Request_Status", count(*)
FROM public.mudryia_requests
WHERE "Request_Status" IN ('تم الارسال','لم يتم الارسال','تم الرفع ع المنظومة','لم يتم الرفع ع المنظومة')
GROUP BY "Request_Status"
ORDER BY tbl, status;

COMMIT;
