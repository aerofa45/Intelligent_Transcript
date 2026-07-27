from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.embeddings import embed_texts


async def semantic_search(
    db: AsyncSession,
    owner_id: str,
    query: str,
    collection_id: str | None,
    limit: int,
) -> list[dict]:
    [embedding] = await embed_texts([query])
    collection_filter = "AND c.id = :collection_id" if collection_id else ""
    sql = text(f"""
        SELECT c.id AS collection_id, c.title AS collection_title,
               v.id AS video_id, v.title AS video_title, v.youtube_video_id,
               s.start_seconds, s.end_seconds, s.text,
               1 - (s.embedding <=> CAST(:embedding AS vector)) AS score
        FROM transcript_segments s
        JOIN videos v ON v.id = s.video_id
        JOIN collections c ON c.id = v.collection_id
        WHERE c.owner_id = :owner_id
          AND s.embedding IS NOT NULL
          {collection_filter}
        ORDER BY s.embedding <=> CAST(:embedding AS vector)
        LIMIT :limit
    """)
    rows = (
        (
            await db.execute(
                sql,
                {
                    "embedding": str(embedding),
                    "owner_id": owner_id,
                    "limit": limit,
                    **({"collection_id": collection_id} if collection_id else {}),
                },
            )
        )
        .mappings()
        .all()
    )
    output = []
    for row in rows:
        item = dict(row)
        seconds = int(item["start_seconds"])
        item["watch_url"] = (
            f"https://www.youtube.com/watch?v={item['youtube_video_id']}&t={seconds}s"
        )
        output.append(item)
    return output
