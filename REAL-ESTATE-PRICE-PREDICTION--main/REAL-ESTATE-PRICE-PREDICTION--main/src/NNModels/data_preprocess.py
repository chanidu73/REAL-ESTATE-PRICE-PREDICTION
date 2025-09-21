import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
import tensorflow as tf
from tensorflow.keras import layers ,Model
from tensorflow.keras.layers import TextVectorization

def Data_preprocessing(df="primelands_1to30.csv"):
    df = pd.read_csv(df)

    df = df[['slug', 'city_area', 'status', 'facilities', 'perch_price_lkr']].dropna()

    df['Has_Water'] = df['facilities'].str.contains("water", case=False, na=False).astype(int)
    df['Has_Electricity'] = df['facilities'].str.contains("electricity", case=False, na=False).astype(int)
    df['Has_Road'] = df['facilities'].str.contains("road", case=False, na=False).astype(int)

    y = np.log1p(df['perch_price_lkr'])

    slug_vocab = df['slug'].nunique()
    city_vocab = df['city_area'].nunique()
    status_vocab = df['status'].nunique()

    train, test = train_test_split(df, test_size=0.2, random_state=42)

    return df , train , test 

# max_tokens =2000
# max_len =100

# text_vectorizer = TextVectorization(
#     max_tokens=max_tokens, 
#     output_mode= "int", 
#     output_sequence_length=max_len
# )


# text_vectorizer.adapt(df["about"].astype(str).values)


# slug_in = layers.Input(shape=(1,), name="slug")
# city_in = layers.Input(shape=(1,), name="city_area")
# status_in = layers.Input(shape=(1,), name="status")
# facilities_in = layers.Input(shape=(3,), name="facilities") 
# about_in = layers.Input(shape=(1,), dtype=tf.string, name="about") 



# slug_emb = layers.Embedding(input_dim=slug_vocab+1, output_dim=8)(slug_in)
# slug_emb = layers.Flatten()(slug_emb)

# city_emb = layers.Embedding(input_dim=city_vocab+1, output_dim=8)(city_in)
# city_emb = layers.Flatten()(city_emb)

# status_emb = layers.Embedding(input_dim=status_vocab+1, output_dim=4)(status_in)
# status_emb = layers.Flatten()(status_emb)

# x_text = text_vectorizer(about_in)
# x_text = layers.Enbedding(input_dim=max_tokens , output_dim=32)(x_text)
# x_text = layers.GlobleAveragePooling1D()(x_text)


# x = layers.Concatenate()([slug_emb, city_emb, status_emb, facilities_in , x_text])


# x = layers.Dense(128, activation="relu")(x)
# x = layers.Dropout(0.3)(x)
# x = layers.Dense(64, activation="relu")(x)
# x = layers.Dropout(0.2)(x)
# output = layers.Dense(1)(x)  

# model = Model(inputs=[slug_in, city_in, status_in, facilities_in , about_in], outputs=output)
# model.compile(optimizer="adam", loss="mse", metrics=["mae"])

# model.summary()