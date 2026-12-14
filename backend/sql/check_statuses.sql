SELECT 'requests.Survey_Status' AS col, "Survey_Status" AS val, count(*) AS cnt
FROM public.requests GROUP BY "Survey_Status" ORDER BY "Survey_Status";
SELECT 'requests.Request_Status' AS col, "Request_Status" AS val, count(*) AS cnt
FROM public.requests GROUP BY "Request_Status" ORDER BY "Request_Status";
SELECT 'mudryia_requests.Survey_Status' AS col, "Survey_Status" AS val, count(*) AS cnt
FROM public.mudryia_requests GROUP BY "Survey_Status" ORDER BY "Survey_Status";
SELECT 'mudryia_requests.Request_Status' AS col, "Request_Status" AS val, count(*) AS cnt
FROM public.mudryia_requests GROUP BY "Request_Status" ORDER BY "Request_Status";
