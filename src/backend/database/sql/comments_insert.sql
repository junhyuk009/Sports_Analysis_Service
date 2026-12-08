INSERT INTO public.comments
    (user_id, target_type, target_id, content)
VALUES (%s, %s, %s, %s)
RETURNING id, user_id;
